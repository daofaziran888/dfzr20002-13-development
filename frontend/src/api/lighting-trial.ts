/** 灯光试灯交接 API：交接视图与领用/开试/交回/撤回动作。 */
import { request } from './client'
import type { TrialActionResult, TrialBoard } from '@/data/lighting-trial-types'

const BASE = '/api/lighting-trial'

export async function fetchTrialBoard(boothNo?: string): Promise<TrialBoard> {
  const query = boothNo ? `?booth_no=${encodeURIComponent(boothNo)}` : ''
  const response = await request(`${BASE}/board${query}`)
  if (!response.ok) throw new Error('试灯交接视图读取失败')
  return await response.json()
}

async function post(path: string, body: Record<string, unknown> = {}): Promise<TrialActionResult> {
  const response = await request(`${BASE}/${path}`, {
    method: 'POST',
    body: JSON.stringify(body),
  })
  return await response.json()
}

export function acquireChannel(id: number, at?: string): Promise<TrialActionResult> {
  return post(`${id}/acquire`, at ? { at } : {})
}

export function startTrial(id: number, at?: string): Promise<TrialActionResult> {
  return post(`${id}/start`, at ? { at } : {})
}

export function returnTrial(id: number, measuredKelvin: string, at?: string): Promise<TrialActionResult> {
  return post(`${id}/return`, { measured_kelvin: measuredKelvin, ...(at ? { at } : {}) })
}

export function withdrawTrial(id: number): Promise<TrialActionResult> {
  return post(`${id}/withdraw`)
}
