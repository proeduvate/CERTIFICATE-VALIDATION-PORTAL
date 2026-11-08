import { api } from '../lib/apiClient';
import { API_BASE_URL } from '../config';

/**
 * Letters of Recommendation (LOR) Service
 */

export function listLors(options) {
    return api.get('/lors/', options);
}

export function getLor(internId, options) {
    return api.get(`/lors/${internId}`, options);
}

export function createLor(payload) {
    return api.post('/lors/', payload);
}

export function updateLor(internId, payload) {
    return api.put(`/lors/${internId}`, payload);
}

export function freezeLor(internId, payload) {
    return api.post(`/lors/${internId}/freeze`, payload);
}

export function unfreezeLor(internId) {
    return api.post(`/lors/${internId}/unfreeze`);
}

export function uploadLorCanvas(internId, payload) {
    return api.post(`/lors/${internId}/upload-canvas`, payload);
}

export function deleteLor(internId) {
    return api.delete(`/lors/${internId}`);
}

export function getLorDownloadUrl(internId) {
    return `${API_BASE_URL}/lors/${internId}/download`;
}

export function getLorImageUrl(internId) {
    return `${API_BASE_URL}/lors/${internId}/image`;
}
