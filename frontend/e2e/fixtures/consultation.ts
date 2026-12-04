/**
 * REAL server-sent streams of POST /api/v1/consultations/stream (real corpus, real validator, real citations
 * and wire format; only the generator is scripted per case). Do not edit the JSON by hand: regenerate it with
 * `cd backend && uv run python -m tests.support.capture_streams`. A backend test fails if it goes stale.
 */
import captured from './consultation-streams.json';

export const QUESTION: string = captured.question;

/** The follow-up of the captures (spec 006) and the conversation it was asked with. */
export const followUp: { question: string } = captured.followUp;

export const streams = captured.streams;

export type StreamName = keyof typeof captured.streams;

/** Problem details as the API answers them BEFORE a stream opens (RFC 9457). */
export const rateLimited = {
  type: 'urn:drtc-chatbot:problem:rate_limited',
  title: 'Too Many Requests',
  status: 429,
  detail: 'Hizo demasiadas consultas seguidas. Inténtelo de nuevo en 42 segundos.',
  code: 'rate_limited',
  request_id: 'abc',
};
