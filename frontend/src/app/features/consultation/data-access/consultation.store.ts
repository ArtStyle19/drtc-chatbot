import { computed, inject } from '@angular/core';
import {
  patchState,
  signalStore,
  withComputed,
  withHooks,
  withMethods,
  withState,
} from '@ngrx/signals';
import { rxMethod } from '@ngrx/signals/rxjs-interop';
import { HttpErrorResponse } from '@angular/common/http';
import { catchError, EMPTY, finalize, mergeMap, pipe, switchMap, tap } from 'rxjs';

import {
  Consultation,
  ConsultationEvent,
  ConsultationRedaction,
  ConsultationRequest,
  ConsultationSource,
  ConsultationStage,
  FeedbackReason,
  Rating,
  UnderstandingEvent,
} from '../../../core/api/models';
import { toUserMessage } from '../../../core/http/problem-details';
import { ConsultationApi } from './consultation-api';
import {
  ConversationTurn,
  historyOf,
  MAX_KEPT_TURNS,
  MAX_PRIOR_TURNS,
  TurnVote,
} from './conversation';
import { ConversationStorage } from './conversation-storage';
import { FeedbackApi } from './feedback-api';

/** The server's own limit for a question (backend MAX_QUESTION_CHARS). */
export const MAX_QUESTION_LENGTH = 600;

type Status = 'idle' | 'streaming' | 'done' | 'error';

interface ConsultationState {
  readonly status: Status;
  /** The stage the server announced last (what is happening now). */
  readonly stage: ConsultationStage | null;
  /** The provisions found, as soon as the server has them (citations only, nothing that backs the answer yet). */
  readonly sources: readonly ConsultationSource[];
  readonly redactions: readonly ConsultationRedaction[];
  /** How the follow-up in flight was understood, before searching with it (spec 006). */
  readonly understood: UnderstandingEvent | null;
  /** Whether the consultation in flight carries earlier turns. */
  readonly followUp: boolean;
  /** The final result: a validated answer or an abstention. */
  readonly result: Consultation | null;
  readonly error: string | null;
  /** The finished turns of this tab's conversation, oldest first. */
  readonly turns: readonly ConversationTurn[];
}

const current = {
  status: 'idle' as Status,
  stage: null,
  sources: [],
  redactions: [],
  understood: null,
  followUp: false,
  result: null,
  error: null,
} satisfies Omit<ConsultationState, 'turns'>;

const initialState: ConsultationState = { ...current, turns: [] };

const CUT_SHORT = 'La conexión se cerró antes de que terminara la respuesta. Intente nuevamente.';
const UNEXPECTED = 'Ocurrió un error inesperado. Intente nuevamente.';

/** Server messages written for people (the codes the use case emits on its own). */
const FRIENDLY_ERRORS: Record<string, string> = {
  consultation_busy: 'Hay muchas consultas en curso. Inténtelo de nuevo en unos segundos.',
};

export interface AskOptions {
  /** The person corrected how the follow-up was understood: the server uses it as written. */
  readonly standalone?: boolean;
}

/**
 * State of the «Consultas» page: a conversation of this tab (spec 006). Each question goes with the last three
 * finished turns, so a follow-up can be understood. Asking again replaces the one in flight (switchMap
 * unsubscribes, which aborts the request, and the server stops paying the provider), so a slow answer can never
 * overwrite a newer one. Exactly one terminal event counts; anything after it is ignored. The finished turns are
 * kept in `sessionStorage` as the server returned them (masked); what the person typed lives only in memory,
 * for «Reintentar».
 */
export const ConsultationStore = signalStore(
  withState(initialState),
  withComputed((store) => ({
    isStreaming: computed(() => store.status() === 'streaming'),
    answer: computed(() => store.result()?.answer ?? null),
    abstention: computed(() => store.result()?.abstention ?? null),
    generator: computed(() => store.result()?.generator ?? null),
    /** The sources to show: the final ones once they exist, the ones found so far before that. */
    shownSources: computed(() => store.result()?.sources ?? store.sources()),
    /** More finished turns than go with a question: the screen says only the last ones are used. */
    beyondContext: computed(() => store.turns().length > MAX_PRIOR_TURNS),
  })),
  withMethods((store, api = inject(ConsultationApi), storage = inject(ConversationStorage)) => {
    const feedback = inject(FeedbackApi);
    let lastRequest: ConsultationRequest | null = null;
    let nextId = 1;

    function setVote(id: number, vote: TurnVote): void {
      const turns = store.turns().map((turn) => (turn.id === id ? { ...turn, vote } : turn));
      patchState(store, { turns });
      storage.save(turns);
    }

    const sendVote = rxMethod<{ id: number; receipt: string; vote: TurnVote }>(
      pipe(
        mergeMap(({ id, receipt, vote }) =>
          feedback.vote({ receipt, rating: vote.rating, reason: vote.reason }).pipe(
            tap(() => setVote(id, { ...vote, status: 'sent' })),
            catchError((error: unknown) => {
              const expired =
                error instanceof HttpErrorResponse &&
                (error.error as { code?: string } | null)?.code === 'receipt_expired';
              setVote(id, { ...vote, status: expired ? 'expired' : 'failed' });
              return EMPTY;
            }),
          ),
        ),
      ),
    );

    function finish(result: Consultation): void {
      const asked = result.question?.asked ?? lastRequest?.question ?? '';
      const turn: ConversationTurn = { id: nextId++, asked, result };
      const turns = [...store.turns(), turn].slice(-MAX_KEPT_TURNS);
      patchState(store, { status: 'done', result, redactions: result.redactions, turns });
      storage.save(turns);
    }

    function apply(event: ConsultationEvent): void {
      if (store.status() !== 'streaming') return; // after the terminal event nothing counts
      switch (event.type) {
        case 'stage':
          patchState(store, { stage: event.stage });
          break;
        case 'understanding':
          patchState(store, { understood: event });
          break;
        case 'sources':
          patchState(store, { sources: event.sources, redactions: event.redactions });
          break;
        case 'answer':
        case 'abstention':
          finish(event);
          break;
        case 'error':
          patchState(store, {
            status: 'error',
            error: FRIENDLY_ERRORS[event.code] ?? UNEXPECTED,
          });
          break;
      }
    }

    const run = rxMethod<ConsultationRequest>(
      pipe(
        switchMap((request) => {
          patchState(store, {
            ...current,
            status: 'streaming',
            followUp: (request.history?.length ?? 0) > 0,
          });
          return api.stream(request).pipe(
            tap(apply),
            catchError((error: unknown) => {
              patchState(store, { status: 'error', error: toUserMessage(error) });
              return EMPTY;
            }),
            finalize(() => {
              // The stream ended without a terminal event (a proxy cut it): say so instead of hanging.
              if (store.status() === 'streaming') {
                patchState(store, { status: 'error', error: CUT_SHORT });
              }
            }),
          );
        }),
      ),
    );

    return {
      ask(question: string, options: AskOptions = {}): void {
        const text = question.trim();
        if (!text) {
          patchState(store, current);
          return;
        }
        const history = historyOf(store.turns());
        lastRequest = {
          question: text,
          history,
          standalone: history.length > 0 && !!options.standalone,
        };
        run(lastRequest);
      },
      /**
       * Ask exactly the same question again, with the same conversation (the «Reintentar» button). Retrying a
       * finished result (an abstention because the provider failed) replaces it instead of adding a turn.
       */
      retry(): void {
        if (!lastRequest) return;
        if (store.status() === 'done') {
          const turns = store.turns().slice(0, -1);
          patchState(store, { turns });
          storage.save(turns);
        }
        run(lastRequest);
      },
      /** Forget the consultation in flight (the conversation stays). */
      reset(): void {
        lastRequest = null;
        patchState(store, current);
      },
      /**
       * 👍 or 👎 with a reason on one turn (spec 006). The receipt the server signed with that result goes back;
       * nothing of what was asked or answered. Voting again replaces the vote.
       */
      vote(id: number, rating: Rating, reason: FeedbackReason | null = null): void {
        const turn = store.turns().find((t) => t.id === id);
        const receipt = turn?.result.feedback?.receipt;
        if (!turn || !receipt || turn.vote?.status === 'expired') return;
        const vote: TurnVote = {
          rating,
          reason: rating === 'up' ? null : reason,
          status: 'sending',
        };
        setVote(id, vote);
        sendVote({ id, receipt, vote });
      },
      /** «Nueva conversación»: forget everything, here and in the tab's storage. */
      newConversation(): void {
        lastRequest = null;
        patchState(store, initialState);
        storage.clear();
      },
      restore(): void {
        const turns = storage.load();
        nextId = turns.reduce((max, turn) => Math.max(max, turn.id), 0) + 1;
        patchState(store, { turns });
      },
    };
  }),
  withHooks({
    onInit(store) {
      store.restore(); // a reload keeps the conversation of the tab
    },
  }),
);
