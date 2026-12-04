import { HttpClient } from '@angular/common/http';
import { inject, Service } from '@angular/core';
import { Observable } from 'rxjs';

import { FeedbackRecorded, FeedbackRequest } from '../../../core/api/models';

/** HTTP adapter of the votes (spec 006): the signed receipt of the result, the vote and the reason. No text. */
@Service()
export class FeedbackApi {
  private readonly http = inject(HttpClient);

  vote(request: FeedbackRequest): Observable<FeedbackRecorded> {
    return this.http.post<FeedbackRecorded>('/api/v1/consultations/feedback', request);
  }
}
