import { NextRequest, NextResponse } from 'next/server';
import { verifyWebhookSignature } from '@/lib/razorpay';
import { db } from '@/lib/prisma';
import { getPlan } from '@/lib/plans';
import { Resend } from 'resend';

const resend = new Resend(process.env.RESEND_API_KEY);
const FROM_EMAIL = process.env.RESEND_FROM_EMAIL || 'VOXAM <noreply@voxam.app>';

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type WebhookPayload = any;

/**
 * POST /api/webhooks/payment
 * Handles Razorpay webhook for one-time payments
 */
export async function POST(request: NextRequest) {
    try {
        const body = await request.text();
        const signature = request.headers.get('x-razorpay-signature');

        if (!signature) {
            console.error('Webhook: Missing signature');
            return NextResponse.json({ error: 'Missing signature' }, { status: 400 });
        }

        // Verify signature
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

            default:
                console.log(`Unhandled webhook event: ${eventType}`);
        }

        return NextResponse.json({ received: true });

    } catch (error) {
        console.error('Webhook error:', error);
        return NextResponse.json(
            { error: 'Webhook processing failed' },
            { status: 500 }
        );
    }
}

/**
 * Handle successful payment - verify amount against plan, then grant credits atomically
 */
async function handlePaymentCaptured(payload: WebhookPayload) {
    const payment = payload.payload.payment.entity;
    const paymentId = payment.id;
    const orderId = payment.order_id;
    const notes = payment.notes || {};

    const userId = notes.userId;
    const planName = notes.planName;
    const region = notes.region;

    if (!userId) {
        console.error('Payment captured but no userId in notes:', orderId);
        return;
    }

    // Idempotency check: skip if this payment was already processed
    const existingTransaction = await db.transaction.findUnique({
        where: { razorpayPaymentId: paymentId },
    });

    if (existingTransaction) {
        console.log(`Payment ${paymentId} already processed, skipping duplicate webhook`);
        return;
    }

    // Verify payment amount against server-side plan definition
    const plan = getPlan(region, planName);

    if (!plan || plan.amount !== payment.amount) {
        console.error(
            `Payment amount mismatch: received ${payment.amount} for plan "${planName}" (region: ${region}), expected ${plan?.amount ?? 'unknown plan'}`
        );
        // Create a PENDING transaction for manual review — do NOT grant credits
        await db.transaction.create({
            data: {
                userId,
                razorpayPaymentId: paymentId,
                razorpayOrderId: orderId,
                amount: payment.amount,
                currency: payment.currency || 'INR',
                status: 'PENDING',
                type: 'PACK_PURCHASE',
                metadata: {
                    planName,
                    region,
                    error: `Amount mismatch: received ${payment.amount}, expected ${plan?.amount ?? 'unknown plan'}`,
                },
            },
        });
        return;
    }

    const user = await db.user.findUnique({ where: { id: userId } });

    if (!user) {
        console.error('User not found:', userId);
        return;
    }

    console.log(`Payment captured for user ${userId}: ${plan.minutes} mins, ${plan.pages} pages, ${plan.chatMessages} chat messages`);

    // Atomic: grant credits + create transaction record together
    await db.$transaction([
        db.user.update({
            where: { id: userId },
            data: {
                voiceMinutesLimit: (user.voiceMinutesLimit || 0) + plan.minutes,
                pagesLimit: (user.pagesLimit || 0) + plan.pages,
                chatMessagesLimit: (user.chatMessagesLimit || 0) + plan.chatMessages,
            },
        }),
        db.transaction.create({
            data: {
                userId,
                razorpayPaymentId: paymentId,
                razorpayOrderId: orderId,
                amount: payment.amount,
                currency: payment.currency || 'INR',
                status: 'SUCCESS',
                type: 'PACK_PURCHASE',
                metadata: {
                    planName,
                    minutes: plan.minutes,
                    pages: plan.pages,
                    chatMessages: plan.chatMessages,
                    region,
                },
            },
        }),
    ]);

    console.log(`User ${userId} credited: ${plan.minutes} mins, ${plan.pages} pages, ${plan.chatMessages} chat messages`);

    // Send payment confirmation email (fire-and-forget — don't fail the webhook)
    try {
        const currencySymbol = plan.currency === 'INR' ? '\u20B9' : '$';
        const displayAmount = (payment.amount / 100).toFixed(plan.currency === 'INR' ? 0 : 2);
        const appUrl = process.env.NEXT_PUBLIC_APP_URL || 'https://voxam.app';

        const creditLines = [
            plan.minutes > 0 ? `<li>+${plan.minutes} voice exam minutes</li>` : '',
            plan.pages > 0 ? `<li>+${plan.pages} document pages</li>` : '',
            plan.chatMessages > 0 ? `<li>+${plan.chatMessages} chat messages</li>` : '',
        ].filter(Boolean).join('');

        await resend.emails.send({
            from: FROM_EMAIL,
            to: user.email,
            subject: `Payment Confirmed \u2014 ${plan.name} Pack`,
            html: `
                <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; max-width: 600px; margin: 0 auto; padding: 40px 20px;">
                  <div style="background-color: white; border-radius: 12px; padding: 32px; box-shadow: 0 1px 3px rgba(0,0,0,0.1);">
                    <h1 style="color: #1F2937; margin: 0 0 16px 0; font-size: 24px;">Payment Confirmed</h1>
                    <p style="color: #374151; margin: 0 0 16px 0;">Hi ${user.name},</p>
                    <p style="color: #374151; margin: 0 0 8px 0;">Your <strong>${plan.name} Pack</strong> purchase was successful.</p>
                    <table style="width: 100%; border-collapse: collapse; margin: 16px 0;">
                      <tr><td style="color: #6B7280; padding: 4px 0;">Amount paid</td><td style="color: #1F2937; padding: 4px 0; text-align: right; font-weight: 600;">${currencySymbol}${displayAmount}</td></tr>
                      <tr><td style="color: #6B7280; padding: 4px 0;">Payment ID</td><td style="color: #1F2937; padding: 4px 0; text-align: right; font-family: monospace; font-size: 13px;">${paymentId}</td></tr>
                    </table>
                    <p style="color: #374151; margin: 16px 0 8px 0; font-weight: 600;">Credits added:</p>
                    <ul style="color: #374151; margin: 0 0 24px 0; padding-left: 20px;">${creditLines}</ul>
                    <a href="${appUrl}/authenticated/documents" style="display: inline-block; padding: 12px 24px; background-color: #EA580C; color: white; text-decoration: none; border-radius: 8px; font-weight: 600;">Start Studying</a>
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
 * Handle failed payment — record for audit
 */
async function handlePaymentFailed(payload: WebhookPayload) {
    const payment = payload.payload.payment.entity;
    const notes = payment.notes || {};

    console.log(`Payment failed for user ${notes.userId}:`, payment.error_description);

    if (!notes.userId) return;

    // Idempotency check: skip if this failed payment was already recorded
    const existing = await db.transaction.findUnique({
        where: { razorpayPaymentId: payment.id },
    });

    if (existing) {
        console.log(`Failed payment ${payment.id} already recorded, skipping duplicate webhook`);
        return;
    }

    await db.transaction.create({
        data: {
            userId: notes.userId,
            razorpayPaymentId: payment.id,
            razorpayOrderId: payment.order_id,
            amount: payment.amount,
            currency: payment.currency || 'INR',
            status: 'FAILED',
            type: 'PACK_PURCHASE',
            metadata: {
                error: payment.error_description,
            },
        },
    });
}
