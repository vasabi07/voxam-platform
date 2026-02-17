export type Region = 'india' | 'global';
export type PlanKey = 'starter' | 'standard' | 'achiever' | 'topup';

export interface PlanDefinition {
    name: string;
    amount: number; // paise (INR) or cents (USD)
    currency: string;
    minutes: number;
    pages: number;
    chatMessages: number;
}

/**
 * Plan definitions for one-time purchases.
 * Single source of truth — used by create-order, webhook verification, and pricing UI.
 *
 * Amount in paise (INR) or cents (USD).
 */
export const PLANS: Record<Region, Record<PlanKey, PlanDefinition>> = {
    india: {
        starter: { name: 'Starter', amount: 39900, currency: 'INR', minutes: 100, pages: 100, chatMessages: 500 },
        standard: { name: 'Standard', amount: 69900, currency: 'INR', minutes: 200, pages: 250, chatMessages: 1000 },
        achiever: { name: 'Achiever', amount: 129900, currency: 'INR', minutes: 350, pages: 500, chatMessages: 1500 },
        topup: { name: 'Top-Up', amount: 19900, currency: 'INR', minutes: 60, pages: 0, chatMessages: 0 },
    },
    global: {
        starter: { name: 'Starter', amount: 999, currency: 'USD', minutes: 120, pages: 150, chatMessages: 500 },
        standard: { name: 'Standard', amount: 1999, currency: 'USD', minutes: 250, pages: 350, chatMessages: 1000 },
        achiever: { name: 'Achiever', amount: 2999, currency: 'USD', minutes: 400, pages: 700, chatMessages: 1500 },
        topup: { name: 'Top-Up', amount: 599, currency: 'USD', minutes: 60, pages: 0, chatMessages: 0 },
    },
};

export function getPlan(region: string, planKey: string): PlanDefinition | undefined {
    const r = (region === 'india' ? 'india' : 'global') as Region;
    return PLANS[r]?.[planKey as PlanKey];
}
