import { NextRequest, NextResponse } from 'next/server';
import { razorpay } from '@/lib/razorpay';
import { db } from '@/lib/prisma';
import { getClaims } from '@/lib/session';
import { getPlan } from '@/lib/plans';
import { Product } from '@/app/generated/prisma';

/**
 * POST /api/payment/create-order
 * Creates a Razorpay order for a one-time plan purchase.
 *
 * Body: { product: "CLAT" | "WORKSPACE", planCode: string }
 *
 * Region is determined from the User row (set at signup) or the
 * `region` cookie for first-time purchases.
 */
export async function POST(request: NextRequest) {
    try {
        const claims = await getClaims();
        if (!claims?.sub) {
            return NextResponse.json({ error: 'Unauthorized' }, { status: 401 });
        }

        const userId = claims.sub;
        const body = await request.json();
        const { product, planCode } = body;

        if (!planCode) {
            return NextResponse.json({ error: 'planCode is required' }, { status: 400 });
        }
        if (!product || (product !== 'CLAT' && product !== 'WORKSPACE')) {
            return NextResponse.json({ error: 'product must be CLAT or WORKSPACE' }, { status: 400 });
        }
        const productEnum = product as Product;

        const cookieRegion = request.cookies.get('region')?.value || 'india';

        const user = await db.user.upsert({
            where: { id: userId },
            update: {},
            create: {
                id: userId,
                email: claims.email || '',
                name: claims.email?.split('@')[0] || 'User',
                region: cookieRegion,
            },
        });

        const region = user.region || cookieRegion;
        const plan = await getPlan(productEnum, planCode, region);
        if (!plan) {
            return NextResponse.json({ error: 'Invalid plan' }, { status: 400 });
        }
        if (plan.priceMinor <= 0) {
            return NextResponse.json({ error: 'Free plans do not require payment' }, { status: 400 });
        }

        const order = await razorpay.orders.create({
            amount: plan.priceMinor,
            currency: plan.currency,
            receipt: `ord_${Date.now()}`,
            notes: {
                userId,
                product: plan.product,
                planId: plan.id,
                planCode: plan.code,
                region: plan.region || region,
            },
        });

        return NextResponse.json({
            success: true,
            orderId: order.id,
            amount: order.amount,
            currency: order.currency,
            planId: plan.id,
            planName: plan.displayName,
            keyId: process.env.RAZORPAY_KEY_ID,
        });

    } catch (error: unknown) {
        console.error('Error creating order:', error);
        const errorMessage = error instanceof Error ? error.message : 'Failed to create order';
        return NextResponse.json({ error: errorMessage }, { status: 500 });
    }
}
