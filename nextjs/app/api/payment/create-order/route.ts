import { NextRequest, NextResponse } from 'next/server';
import { razorpay } from '@/lib/razorpay';
import { db } from '@/lib/prisma';
import { getClaims } from '@/lib/session';
import { getPlan } from '@/lib/plans';

/**
 * POST /api/payment/create-order
 * Creates a Razorpay order for one-time payment
 * 
 * Body: { planName: 'starter' | 'standard' | 'achiever' | 'topup' }
 * Region is determined by cookie or request header
 */
export async function POST(request: NextRequest) {
    try {
        // Get authenticated user
        const claims = await getClaims();
        if (!claims?.sub) {
            return NextResponse.json({ error: 'Unauthorized' }, { status: 401 });
        }

        const userId = claims.sub;
        const { planName } = await request.json();

        if (!planName) {
            return NextResponse.json(
                { error: 'planName is required' },
                { status: 400 }
            );
        }

        // Determine region:
        // 1. For new users: Use cookie (set by middleware geo-detection)
        // 2. For existing users: Use stored User.region from DB
        const cookieRegion = request.cookies.get('region')?.value || 'india';

        // Upsert user, saving region on first create
        const user = await db.user.upsert({
            where: { id: userId },
            update: {},
            create: {
                id: userId,
                email: claims.email || '',
                name: claims.email?.split('@')[0] || 'User',
                region: cookieRegion,  // Save detected region on signup
            },
        });

        // Use stored region for pricing (not current location)
        const region = user.region || cookieRegion;

        const plan = getPlan(region, planName);
        if (!plan) {
            return NextResponse.json(
                { error: 'Invalid plan name' },
                { status: 400 }
            );
        }

        // Create Razorpay order
        const order = await razorpay.orders.create({
            amount: plan.amount,
            currency: plan.currency,
            receipt: `ord_${Date.now()}`,  // Max 40 chars
            notes: {
                userId: userId,
                planName: planName,
                region: region,
                minutes: plan.minutes.toString(),
                pages: plan.pages.toString(),
                chatMessages: plan.chatMessages.toString(),
            },
        });

        return NextResponse.json({
            success: true,
            orderId: order.id,
            amount: order.amount,
            currency: order.currency,
            planName: plan.name,
            minutes: plan.minutes,
            keyId: process.env.RAZORPAY_KEY_ID,
        });

    } catch (error: unknown) {
        console.error('Error creating order:', error);
        const errorMessage = error instanceof Error ? error.message : 'Failed to create order';
        return NextResponse.json(
            { error: errorMessage },
            { status: 500 }
        );
    }
}
