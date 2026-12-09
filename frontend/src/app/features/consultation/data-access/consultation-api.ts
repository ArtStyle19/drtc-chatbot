import { HttpClient, HttpDownloadProgressEvent, HttpEventType } from '@angular/common/http';
import { inject, Service } from '@angular/core';
import { Observable } from 'rxjs';

import { Consultation, ConsultationEvent, ConsultationRequest } from '../../../core/api/models';
import { SseParser } from './sse-parser';

const EVENT_TYPES = new Set(['stage', 'understanding', 'sources', 'answer', 'abstention', 'error']);

/** A `data:` payload as an event, or null when it is not one of ours (a stray line is skipped, never shown). */
export function toConsultationEvent(data: string): ConsultationEvent | null {
  try {
    const value: unknown = JSON.parse(data);
    const type = (value as { type?: unknown } | null)?.type;
    return typeof type === 'string' && EVENT_TYPES.has(type) ? (value as ConsultationEvent) : null;
  } catch {
    return null;
  }
}

/**
 * HTTP adapter of the cited answers. The question (and the earlier turns of a follow-up) travel in the body,
 * never in the address.
 *
 * `stream` reads POST /api/v1/consultations/stream as it arrives (`reportDownloadProgress` with a text response gives
 * the body so far in `partialText`) and emits each event once. Unsubscribing aborts the request, which is
 * how the server learns that nobody is waiting any more and stops paying the provider. `ask` is the same
 * consultation in one response (the fallback and the simplest thing to test against).
 */
@Service()
export class ConsultationApi {
  private readonly http = inject(HttpClient);

  ask(request: ConsultationRequest): Observable<Consultation> {
    return this.http.post<Consultation>('/api/v1/consultations', request);
  }

  stream(request: ConsultationRequest): Observable<ConsultationEvent> {
    return new Observable<ConsultationEvent>((subscriber) => {
      const parser = new SseParser();
      const emit = (messages: readonly { data: string }[]) => {
        for (const message of messages) {
          const event = toConsultationEvent(message.data);
          if (event) subscriber.next(event);
        }
      };
      const subscription = this.http
        .post('/api/v1/consultations/stream', request, {
          observe: 'events',
          reportDownloadProgress: true,
          responseType: 'text',
        })
        .subscribe({
          next: (event) => {
            if (event.type === HttpEventType.DownloadProgress) {
              emit(parser.feedAccumulated((event as HttpDownloadProgressEvent).partialText ?? ''));
            } else if (event.type === HttpEventType.Response) {
              emit(parser.feedAccumulated(event.body ?? ''));
              emit(parser.finish());
            }
          },
          error: (error: unknown) => subscriber.error(error),
          complete: () => subscriber.complete(),
        });
      return () => subscription.unsubscribe();
    });
  }
}
