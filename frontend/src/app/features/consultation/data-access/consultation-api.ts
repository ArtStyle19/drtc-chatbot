import { HttpClient } from '@angular/common/http';
import { inject, Service } from '@angular/core';
import { Observable } from 'rxjs';

import { Consultation } from '../../../core/api/models';

/** HTTP adapter of the cited answers (POST /api/v1/consultations). The question travels in the body. */
@Service()
export class ConsultationApi {
  private readonly http = inject(HttpClient);

  ask(question: string): Observable<Consultation> {
    return this.http.post<Consultation>('/api/v1/consultations', { question });
  }
}
