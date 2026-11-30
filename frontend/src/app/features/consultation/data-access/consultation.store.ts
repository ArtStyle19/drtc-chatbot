import { computed, inject } from '@angular/core';
import { patchState, signalStore, withComputed, withMethods, withState } from '@ngrx/signals';
import { rxMethod } from '@ngrx/signals/rxjs-interop';
import { catchError, EMPTY, pipe, switchMap, tap } from 'rxjs';

import { Consultation } from '../../../core/api/models';
import { toUserMessage } from '../../../core/http/problem-details';
import { ConsultationApi } from './consultation-api';

/** The server's own limit for a question (backend MAX_QUESTION_CHARS). */
export const MAX_QUESTION_LENGTH = 600;

type Status = 'idle' | 'loading' | 'done' | 'error';

interface ConsultationState {
  readonly status: Status;
  readonly result: Consultation | null;
  readonly error: string | null;
}

const initialState: ConsultationState = { status: 'idle', result: null, error: null };

/**
 * State of the «Consultas» page. One question, one answer: asking again replaces the call in flight
 * (switchMap unsubscribes, which aborts the HTTP request and lets the server stop paying the provider).
 * The question itself is NOT kept here: only the page's form holds it, and nothing stores it.
 */
export const ConsultationStore = signalStore(
  withState(initialState),
  withComputed((store) => ({
    isLoading: computed(() => store.status() === 'loading'),
    answer: computed(() => store.result()?.answer ?? null),
    abstention: computed(() => store.result()?.abstention ?? null),
    sources: computed(() => store.result()?.sources ?? []),
    redactions: computed(() => store.result()?.redactions ?? []),
  })),
  withMethods((store, api = inject(ConsultationApi)) => {
    const run = rxMethod<string>(
      pipe(
        switchMap((question) => {
          patchState(store, { status: 'loading', result: null, error: null });
          return api.ask(question).pipe(
            tap((result) => patchState(store, { status: 'done', result })),
            catchError((error: unknown) => {
              patchState(store, { status: 'error', error: toUserMessage(error) });
              return EMPTY;
            }),
          );
        }),
      ),
    );

    return {
      ask(question: string): void {
        const text = question.trim();
        if (!text) {
          patchState(store, initialState);
          return;
        }
        run(text);
      },
      reset(): void {
        patchState(store, initialState);
      },
    };
  }),
);
