/** 统一 API 封装：开发走 Vite 代理，生产与后端同源。 */
const BASE = '/api'

async function request(path, options = {}) {
  const resp = await fetch(`${BASE}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...options
  })
  if (!resp.ok) {
    const detail = await resp.json().catch(() => ({}))
    throw new Error(detail.detail || `请求失败 ${resp.status}`)
  }
  return resp.json()
}

export const api = {
  health: () => request('/health'),
  plan: (data) => request('/plan', { method: 'POST', body: JSON.stringify(data) }),
  modify: (data) => request('/modify', { method: 'POST', body: JSON.stringify(data) }),
  chatModify: (data) => request('/chat/modify', { method: 'POST', body: JSON.stringify(data) }),
  chatHistory: (planId) => request(`/chat/${planId}`),
  config: () => request('/config'),
  history: () => request('/history'),
  getHistory: (id) => request(`/history/${id}`),
  deleteHistory: (id) => request(`/history/${id}`, { method: 'DELETE' }),
  cities: () => request('/cities'),
  cityAttractions: (city) => request(`/cities/${encodeURIComponent(city)}/attractions`),
  tools: () => request('/tools'),
  planTrace: (id) => request(`/plan/${id}/trace`),
  knowledgeStats: () => request('/knowledge/stats'),
  evalCases: () => request('/eval/cases'),
  evalConfig: () => request('/eval/config'),
  evalRun: (data) => request('/eval/run', { method: 'POST', body: JSON.stringify(data) }),
  evalReport: () => request('/eval/report')
}
