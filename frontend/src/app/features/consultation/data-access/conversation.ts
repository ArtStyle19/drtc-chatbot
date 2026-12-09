import { Consultation, FeedbackReason, PriorTurn, Rating } from '../../../core/api/models';

/** How many earlier turns go with a follow-up (backend MAX_PRIOR_TURNS). */
export const MAX_PRIOR_TURNS = 3;
/** The longest conclusion the server accepts per turn (backend MAX_CONCLUSION_CHARS). */
export const MAX_CONCLUSION_LENGTH = 1200;
/** Turns kept in the tab; older ones are dropped. */
export const MAX_KEPT_TURNS = 20;

/** The vote on a turn (spec 006): what the person chose and whether the server has it. */
export interface TurnVote {
  readonly rating: Rating;
  readonly reason: FeedbackReason | null;
  readonly status: 'sending' | 'sent' | 'failed' | 'expired';
}

/** One finished consultation of the conversation: only what the server returned, already masked. */
export interface ConversationTurn {
  readonly id: number;
  /** What the person asked, as the SERVER masked it (never the raw text: it may have held a DNI). */
  readonly asked: string;
  readonly result: Consultation;
  readonly vote?: TurnVote;
}

function conclusionOf(result: Consultation): string | null {
  const claims = result.answer?.sections.conclusion ?? [];
  if (claims.length === 0) return null;
  const text = claims.map((claim) => claim.text).join(' ');
  if (text.length <= MAX_CONCLUSION_LENGTH) return text;
  const cut = text.slice(0, MAX_CONCLUSION_LENGTH);
  return cut.slice(0, Math.max(cut.lastIndexOf(' '), 1));
}

/**
 * The earlier turns that go with a follow-up: the last three, each with the COMPLETE question it was answered
 * with (so it can be understood on its own) and its validated conclusion. An abstention has no conclusion.
 */
export function historyOf(turns: readonly ConversationTurn[]): PriorTurn[] {
  return turns.slice(-MAX_PRIOR_TURNS).map((turn) => ({
    question: turn.result.question?.used ?? turn.asked,
    conclusion: conclusionOf(turn.result),
  }));
}
