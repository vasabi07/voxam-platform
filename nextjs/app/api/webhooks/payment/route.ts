import { NextRequest, NextResponse } from 'next/server';
import { verifyWebhookSignature } from '@/lib/razorpay';
import { db } from '@/lib/prisma';
import { Resend } from 'resend';
import type { Plan } from '@/app/generated/prisma';

const resend = new Resend(process.env.RESEND_API_KEY);
const FROM_EMAIL = process.env.RESEND_FROM_EMAIL || 'VOXAM <noreply@voxam.in>';

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type WebhookPayload = any;

/**
 * POST /api/webhooks/payment
 * Razorpay one-time-payment webhook. Single handler for both products;
 * branches on `Plan.product` when upserting the Entitlement row.
 */
export async function POST(request: NextRequest) {
    try {
        const body = await request.text();
        const signature = request.headers.get('x-razorpay-signature');

        if (!signature) {
            console.error('Webhook: Missing signature');
            return NextResponse.json({ error: 'Missing signature' }, { status: 400 });
        }

        const isValid = verifyWebhookSignature(body, signature);
        if (!isValid) {
            console.error('Webhook: Invalid signature');
            return NextResponse.json({ error: 'Invalid signature' }, { status: 401 });
        }

        const payload = JSON.parse(body);
        const eventType = payload.event;
        console.log(`Payment webhook received: ${eventType}`);

        switch (eventType) {
            case 'payment.captured':
                await handlePaymentCaptured(payload);
                break;
            case 'payment.failed':
                await handlePaymentFailed(payload);
                break;
            // Refunds: deduct entitlement, log a REFUND transaction.
            // `refund.created` fires when a refund is initiated (by us or by
            // Razorpay processing a customer complaint). We treat that as
            // the moment to revoke entitlement — idempotency prevents
            // double-deduct if `refund.processed` follows.
            case 'refund.created':
            case 'refund.processed':
            case 'payment.refunded':
                await handleRefund(payload);
                break;
            // Disputes: log + flag for manual review. Don't auto-deduct on
            // creation — Razorpay holds the funds anyway. We deduct only
            // if the dispute is lost (chargeback finalised).
            case 'payment.dispute.created':
            case 'dispute.created':
                await handleDisputeCreated(payload);
                break;
            case 'payment.dispute.lost':
            case 'dispute.lost':
                await handleDisputeLost(payload);
                break;
            default:
                console.log(`Unhandled webhook event: ${eventType}`);
        }

        return NextResponse.json({ received: true });
    } catch (error) {
        console.error('Webhook error:', error);
        return NextResponse.json({ error: 'Webhook processing failed' }, { status: 500 });
    }
}

async function handlePaymentCaptured(payload: WebhookPayload) {
    const payment = payload.payload.payment.entity;
    const paymentId = payment.id;
    const orderId = payment.order_id;
    const notes = payment.notes || {};

    const userId = notes.userId;
    const planId = notes.planId;

    if (!userId || !planId) {
        console.error('Payment captured but missing userId/planId in notes:', orderId, notes);
        return;
    }

    // Idempotency: skip if already processed
    const existing = await db.transaction.findUnique({ where: { razorpayPaymentId: paymentId } });
    if (existing) {
        console.log(`Payment ${paymentId} already processed, skipping duplicate`);
        return;
    }

    const plan = await db.plan.findUnique({ where: { id: planId } });
    if (!plan || !plan.active) {
        console.error(`Plan not found or inactive: ${planId}`);
        await recordPendingMismatch(userId, paymentId, orderId, payment, `Plan ${planId} not found or inactive`);
        return;
    }

    if (plan.priceMinor !== payment.amount) {
        console.error(`Amount mismatch: paid ${payment.amount}, expected ${plan.priceMinor} for plan ${plan.id}`);
        await recordPendingMismatch(userId, paymentId, orderId, payment, `Amount mismatch: paid ${payment.amount}, expected ${plan.priceMinor}`, plan);
        return;
    }

    const user = await db.user.findUnique({ where: { id: userId } });
    if (!user) {
        console.error('User not found:', userId);
        return;
    }

    const validUntil = computeValidUntil(plan);

    // Atomic: upsert entitlement + record transaction together.
    // Read-modify-write inside an interactive transaction prevents lost updates.
    await db.$transaction(async (tx) => {
        const existing = await tx.entitlement.findUnique({
            where: { userId_product: { userId, product: plan.product } },
        });

        const nextChatGranted = computeChatGranted(existing?.chatMessagesGranted ?? 0, plan.chatMessages);
        const nextValidUntil = pickLaterValidUntil(existing?.validUntil ?? null, validUntil);

        if (existing) {
            await tx.entitlement.update({
                where: { id: existing.id },
                data: {
                    voiceMinutesGranted: existing.voiceMinutesGranted + plan.voiceMinutes,
                    pagesGranted: existing.pagesGranted + plan.pages,
                    chatMessagesGranted: nextChatGranted,
                    validUntil: nextValidUntil,
                },
            });
        } else {
            await tx.entitlement.create({
                data: {
                    userId,
                    product: plan.product,
                    voiceMinutesGranted: plan.voiceMinutes,
                    pagesGranted: plan.pages,
                    chatMessagesGranted: plan.chatMessages,
                    validUntil,
                },
            });
        }

        await tx.transaction.create({
            data: {
                userId,
                product: plan.product,
                planId: plan.id,
                razorpayPaymentId: paymentId,
                razorpayOrderId: orderId,
                amount: payment.amount,
                currency: payment.currency || plan.currency,
                status: 'SUCCESS',
                type: 'PACK_PURCHASE',
                metadata: {
                    planCode: plan.code,
                    region: plan.region,
                    voiceMinutes: plan.voiceMinutes,
                    pages: plan.pages,
                    chatMessages: plan.chatMessages,
                },
            },
        });
    });

    console.log(`[Payment] User ${userId} entitled (${plan.product}): +${plan.voiceMinutes}min voice, +${plan.pages}pg, chat=${plan.chatMessages}`);

    // Fire-and-forget confirmation email
    try {
        const currencySymbol = plan.currency === 'INR' ? '₹' : '$';
        const displayAmount = (payment.amount / 100).toFixed(plan.currency === 'INR' ? 0 : 2);
        const appUrl = process.env.NEXT_PUBLIC_APP_URL || 'https://www.voxam.in';
        const ctaPath = plan.product === 'CLAT' ? '/clat/pre-exam' : '/workspace/documents';

        const creditLines = [
            plan.voiceMinutes > 0 ? `<li>+${plan.voiceMinutes} voice exam minutes</li>` : '',
            plan.pages > 0 ? `<li>+${plan.pages} document pages</li>` : '',
            plan.chatMessages > 0 ? `<li>+${plan.chatMessages} chat messages</li>` :
                plan.chatMessages < 0 ? `<li>Unlimited chat</li>` : '',
        ].filter(Boolean).join('');

        await resend.emails.send({
            from: FROM_EMAIL,
            to: user.email,
            subject: `Payment Confirmed — ${plan.displayName}`,
            html: `
                <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; max-width: 600px; margin: 0 auto; padding: 40px 20px;">
                  <div style="background-color: white; border-radius: 12px; padding: 32px; box-shadow: 0 1px 3px rgba(0,0,0,0.1);">
                    <h1 style="color: #1F2937; margin: 0 0 16px 0; font-size: 24px;">Payment Confirmed</h1>
                    <p style="color: #374151; margin: 0 0 16px 0;">Hi ${user.name ?? 'there'},</p>
                    <p style="color: #374151; margin: 0 0 8px 0;">Your <strong>${plan.displayName}</strong> purchase was successful.</p>
                    <table style="width: 100%; border-collapse: collapse; margin: 16px 0;">
                      <tr><td style="color: #6B7280; padding: 4px 0;">Amount paid</td><td style="color: #1F2937; padding: 4px 0; text-align: right; font-weight: 600;">${currencySymbol}${displayAmount}</td></tr>
                      <tr><td style="color: #6B7280; padding: 4px 0;">Payment ID</td><td style="color: #1F2937; padding: 4px 0; text-align: right; font-family: monospace; font-size: 13px;">${paymentId}</td></tr>
                    </table>
                    <p style="color: #374151; margin: 16px 0 8px 0; font-weight: 600;">What you've unlocked:</p>
                    <ul style="color: #374151; margin: 0 0 24px 0; padding-left: 20px;">${creditLines}</ul>
                    <a href="${appUrl}${ctaPath}" style="display: inline-block; padding: 12px 24px; background-color: #EA580C; color: white; text-decoration: none; border-radius: 8px; font-weight: 600;">Start Studying</a>
                    <p style="margin: 24px 0 0 0; color: #6B7280; font-size: 14px;">Thanks for your purchase!<br>The VOXAM Team</p>
                  </div>
                </div>
            `,
        });
        console.log(`[Payment] Confirmation email sent to ${user.email}`);
    } catch (emailErr) {
        console.error('[Payment] Failed to send confirmation email:', emailErr);
    }
}

/**
 * `chatMessages = -1` on a plan means "unlimited". Unlimited dominates any
 * positive grant. Otherwise sum positive grants.
 */
function computeChatGranted(existingGranted: number, planGrant: number): number {
    if (existingGranted === -1 || planGrant === -1) return -1;
    return existingGranted + planGrant;
}

function computeValidUntil(plan: Plan): Date | null {
    if (plan.validUntilDate) return plan.validUntilDate;
    if (plan.termDays && plan.termDays > 0) {
        const d = new Date();
        d.setUTCDate(d.getUTCDate() + plan.termDays);
        return d;
    }
    return null;
}

function pickLaterValidUntil(a: Date | null, b: Date | null): Date | null {
    if (!a) return b;
    if (!b) return null; // any null grant = no expiry; preserve that
    return a.getTime() > b.getTime() ? a : b;
}

async function recordPendingMismatch(
    userId: string,
    paymentId: string,
    orderId: string,
    payment: { amount: number; currency?: string; notes?: Record<string, unknown> },
    error: string,
    plan?: Plan,
) {
    await db.transaction.create({
        data: {
            userId,
            product: plan?.product ?? null,
            planId: plan?.id ?? null,
            razorpayPaymentId: paymentId,
            razorpayOrderId: orderId,
            amount: payment.amount,
            currency: payment.currency || 'INR',
            status: 'PENDING',
            type: 'PACK_PURCHASE',
            metadata: JSON.parse(JSON.stringify({ error, notes: payment.notes ?? {} })),
        },
    });
}

/**
 * Refund — revoke entitlement proportional to the refunded amount.
 *
 * For term-pass plans (validUntilDate / termDays set), any non-zero refund
 * revokes access immediately by setting validUntil to now-1s. For credit
 * packs, we deduct grants × (refund_amount / plan.priceMinor), floored at
 * zero. Used > granted is allowed (the customer was already credited the
 * usage; we don't claw it back).
 *
 * Idempotency: keyed on the refund_id. Multiple Razorpay events
 * (refund.created → refund.processed → payment.refunded) for the same
 * refund collapse to one REFUND transaction.
 */
async function handleRefund(payload: WebhookPayload) {
    // Refund payload shape varies by event: refund.* puts the refund under
    // `payload.refund.entity`; payment.refunded carries it on payment.
    const refundEntity = payload?.payload?.refund?.entity;
    const payment = payload?.payload?.payment?.entity;
    const refundId: string | undefined = refundEntity?.id || payment?.refund_status_id;
    const refundAmount: number | undefined = refundEntity?.amount ?? payment?.amount_refunded;
    const paymentId: string = refundEntity?.payment_id || payment?.id;

    if (!paymentId) {
        console.error('Refund webhook missing payment_id', payload?.event);
        return;
    }

    const originalTx = await db.transaction.findUnique({
        where: { razorpayPaymentId: paymentId },
        include: { plan: true, user: true },
    });
    if (!originalTx || !originalTx.plan || !originalTx.user) {
        console.error(`Refund: original transaction / plan / user not found for payment ${paymentId}`);
        return;
    }

    // Idempotency — has this refund_id already been processed?
    if (refundId) {
        const dup = await db.transaction.findFirst({
            where: { metadata: { path: ['refundId'], equals: refundId } },
        });
        if (dup) {
            console.log(`Refund ${refundId} already recorded, skipping`);
            return;
        }
    }

    const plan = originalTx.plan;
    const amountToRefund = refundAmount ?? plan.priceMinor;
    const refundRatio = Math.max(0, Math.min(1, amountToRefund / plan.priceMinor));

    const voiceDeduct = Math.round(plan.voiceMinutes * refundRatio);
    const pagesDeduct = Math.round(plan.pages * refundRatio);

    await db.$transaction(async (tx) => {
        const ent = await tx.entitlement.findUnique({
            where: { userId_product: { userId: originalTx.userId, product: plan.product } },
        });
        if (ent) {
            const isTermPass = !!(plan.validUntilDate || (plan.termDays && plan.termDays > 0));
            await tx.entitlement.update({
                where: { id: ent.id },
                data: {
                    voiceMinutesGranted: Math.max(0, ent.voiceMinutesGranted - voiceDeduct),
                    pagesGranted: Math.max(0, ent.pagesGranted - pagesDeduct),
                    // Unlimited-chat plans (-1) stay unlimited unless this was the
                    // only granting plan — without per-grant accounting we can't
                    // tell, so leave unlimited intact. Operators can adjust by
                    // hand if it bites.
                    chatMessagesGranted:
                        ent.chatMessagesGranted === -1 || plan.chatMessages === -1
                            ? ent.chatMessagesGranted
                            : Math.max(0, ent.chatMessagesGranted - Math.round(plan.chatMessages * refundRatio)),
                    validUntil: isTermPass && refundRatio > 0 ? new Date(Date.now() - 1000) : ent.validUntil,
                },
            });
        }

        await tx.transaction.create({
            data: {
                userId: originalTx.userId,
                product: plan.product,
                planId: plan.id,
                razorpayPaymentId: `${paymentId}::refund::${refundId ?? Date.now()}`,
                razorpayOrderId: originalTx.razorpayOrderId,
                amount: -amountToRefund,
                currency: originalTx.currency,
                status: 'REFUNDED',
                type: 'REFUND',
                metadata: {
                    refundId,
                    originalPaymentId: paymentId,
                    refundRatio,
                    voiceDeduct,
                    pagesDeduct,
                    event: payload?.event,
                },
            },
        });
    });

    console.log(
        `[Refund] payment=${paymentId} refund=${refundId} amount=${amountToRefund} ratio=${refundRatio.toFixed(2)} ` +
        `→ user=${originalTx.userId} product=${plan.product} voice−${voiceDeduct} pages−${pagesDeduct}`,
    );

    // Fire-and-forget refund email
    try {
        const currencySymbol = originalTx.currency === 'INR' ? '₹' : '$';
        const displayAmount = (amountToRefund / 100).toFixed(originalTx.currency === 'INR' ? 0 : 2);
        await resend.emails.send({
            from: FROM_EMAIL,
            to: originalTx.user.email,
            subject: `Refund Processed — ${plan.displayName}`,
            html: `
                <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; max-width: 600px; margin: 0 auto; padding: 40px 20px;">
                  <div style="background-color: white; border-radius: 12px; padding: 32px; box-shadow: 0 1px 3px rgba(0,0,0,0.1);">
                    <h1 style="color: #1F2937; margin: 0 0 16px 0; font-size: 24px;">Refund Processed</h1>
                    <p style="color: #374151;">Hi ${originalTx.user.name ?? 'there'},</p>
                    <p style="color: #374151;">A refund of <strong>${currencySymbol}${displayAmount}</strong> for your <strong>${plan.displayName}</strong> purchase has been processed.</p>
                    <p style="color: #374151;">Your entitlement has been adjusted accordingly. Funds typically reach your bank within 5–7 business days.</p>
                    <p style="margin: 24px 0 0 0; color: #6B7280; font-size: 14px;">If you didn't request this refund, reply to this email and we'll investigate.<br>The VOXAM Team</p>
                  </div>
                </div>
            `,
        });
    } catch (emailErr) {
        console.error('[Refund] Email send failed:', emailErr);
    }
}

/**
 * Dispute opened (chargeback initiated by cardholder). Log it; do NOT
 * touch entitlement yet. Razorpay holds funds until the dispute is
 * resolved. We flag it for manual review via a PENDING REFUND row so
 * support can investigate before the dispute is lost.
 */
async function handleDisputeCreated(payload: WebhookPayload) {
    const dispute = payload?.payload?.dispute?.entity;
    if (!dispute) return;
    const paymentId = dispute.payment_id;
    const disputeId = dispute.id;

    const originalTx = await db.transaction.findUnique({
        where: { razorpayPaymentId: paymentId },
    });
    if (!originalTx) {
        console.error(`Dispute: original transaction not found for payment ${paymentId}`);
        return;
    }

    // Idempotency
    const dup = await db.transaction.findFirst({
        where: { metadata: { path: ['disputeId'], equals: disputeId } },
    });
    if (dup) return;

    await db.transaction.create({
        data: {
            userId: originalTx.userId,
            product: originalTx.product,
            planId: originalTx.planId,
            razorpayPaymentId: `${paymentId}::dispute::${disputeId}`,
            razorpayOrderId: originalTx.razorpayOrderId,
            amount: -(dispute.amount ?? 0),
            currency: originalTx.currency,
            status: 'PENDING',
            type: 'REFUND',
            metadata: {
                disputeId,
                originalPaymentId: paymentId,
                reasonCode: dispute.reason_code,
                event: payload?.event,
                requires_manual_review: true,
            },
        },
    });

    console.warn(`[Dispute] OPENED on payment ${paymentId} (dispute ${disputeId}, reason ${dispute.reason_code}). Manual review required.`);
}

/**
 * Dispute lost — Razorpay has finalised the chargeback against us.
 * Treat as a full refund and deduct entitlement.
 */
async function handleDisputeLost(payload: WebhookPayload) {
    const dispute = payload?.payload?.dispute?.entity;
    if (!dispute) return;
    const paymentId = dispute.payment_id;

    // Reuse refund logic by synthesising a refund-like payload
    await handleRefund({
        event: 'dispute.lost',
        payload: {
            payment: { entity: { id: paymentId } },
            refund: { entity: { id: `dispute_${dispute.id}`, payment_id: paymentId, amount: dispute.amount } },
        },
    });
    console.warn(`[Dispute] LOST on payment ${paymentId} — entitlement revoked.`);
}

async function handlePaymentFailed(payload: WebhookPayload) {
    const payment = payload.payload.payment.entity;
    const notes = payment.notes || {};
    console.log(`Payment failed for user ${notes.userId}:`, payment.error_description);

    if (!notes.userId) return;

    const existing = await db.transaction.findUnique({ where: { razorpayPaymentId: payment.id } });
    if (existing) {
        console.log(`Failed payment ${payment.id} already recorded, skipping duplicate`);
        return;
    }

    await db.transaction.create({
        data: {
            userId: notes.userId,
            product: (notes.product as 'CLAT' | 'WORKSPACE' | undefined) ?? null,
            planId: notes.planId ?? null,
            razorpayPaymentId: payment.id,
            razorpayOrderId: payment.order_id,
            amount: payment.amount,
            currency: payment.currency || 'INR',
            status: 'FAILED',
            type: 'PACK_PURCHASE',
            metadata: { error: payment.error_description },
        },
    });
}
