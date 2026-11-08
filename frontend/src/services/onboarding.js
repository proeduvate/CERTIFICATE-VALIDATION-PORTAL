import { api } from '../lib/apiClient';

/**
 * Public onboarding submission (No authentication required)
 * @param {object} payload
 * @returns {Promise<{status:string, id:number, name:string, email:string, message:string}>}
 */
export function submitPublicOnboarding(payload) {
    return api.post('/onboarding/submit', payload, { auth: false });
}

/**
 * Admin: List onboarding submissions in the bin
 * @param {object} params
 * @param {string} [params.status='pending'] 'pending' | 'all' | 'onboarded' | 'rejected'
 * @param {string} [params.q] Search term
 * @param {object} [options]
 */
export function listOnboardingSubmissions({ status = 'pending', q } = {}, options) {
    const query = {};
    if (status) query.status = status;
    if (q) query.q = q;
    return api.get('/onboarding/', { ...options, query });
}

/**
 * Admin: Get stats on onboarding submissions
 * @param {object} [options]
 * @returns {Promise<{pending:number, onboarded:number, rejected:number, total:number}>}
 */
export function getOnboardingStats(options) {
    return api.get('/onboarding/stats', options);
}

/**
 * Admin: Get a single onboarding submission details
 * @param {number} id
 * @param {object} [options]
 */
export function getOnboardingSubmission(id, options) {
    return api.get(`/onboarding/${id}`, options);
}

/**
 * Admin: Complete onboarding from the bin into the main interns roster
 * @param {number} id
 * @param {object} payload
 */
export function onboardInternFromBin(id, payload) {
    return api.post(`/onboarding/${id}/onboard`, payload);
}

/**
 * Admin: Reject / dismiss an onboarding submission
 * @param {number} id
 */
export function rejectOnboardingSubmission(id) {
    return api.post(`/onboarding/${id}/reject`);
}

/**
 * Admin: Delete an onboarding submission from the bin
 * @param {number} id
 */
export function deleteOnboardingSubmission(id) {
    return api.delete(`/onboarding/${id}`);
}
