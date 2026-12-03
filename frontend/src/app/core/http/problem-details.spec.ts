import { HttpErrorResponse } from '@angular/common/http';

import { toUserMessage } from './problem-details';

const problem = {
  code: 'rate_limited',
  detail: 'Hizo demasiadas consultas seguidas.',
  request_id: 'abcdef123456',
};

describe('toUserMessage', () => {
  it('shows the Spanish detail of the codes written for people', () => {
    expect(toUserMessage(new HttpErrorResponse({ status: 429, error: problem }))).toBe(
      'Hizo demasiadas consultas seguidas.',
    );
  });

  it('reads the same problem when the body arrived as text (a request made with responseType text)', () => {
    const error = new HttpErrorResponse({ status: 429, error: JSON.stringify(problem) });

    expect(toUserMessage(error)).toBe('Hizo demasiadas consultas seguidas.');
  });

  it('never shows the English detail of a code that is not written for people', () => {
    const error = new HttpErrorResponse({
      status: 400,
      error: JSON.stringify({
        code: 'domain_error',
        detail: 'Something technical',
        request_id: 'abcdef123456',
      }),
    });

    expect(toUserMessage(error)).toBe(
      'No se pudo completar la solicitud (código abcdef12). Intente nuevamente.',
    );
  });

  it('copes with a text body that is not JSON, an empty body and an unexpected value', () => {
    expect(
      toUserMessage(new HttpErrorResponse({ status: 502, error: '<html>Bad gateway</html>' })),
    ).toContain('El servidor tuvo un problema');
    expect(toUserMessage(new HttpErrorResponse({ status: 400, error: null }))).toBe(
      'No se pudo completar la solicitud. Intente nuevamente.',
    );
    expect(toUserMessage(new Error('x'))).toBe('Ocurrió un error inesperado. Intente nuevamente.');
    expect(toUserMessage(new HttpErrorResponse({ status: 0 }))).toContain('No se pudo conectar');
  });

  it('says what a 404 means on the screen that asked', () => {
    expect(toUserMessage(new HttpErrorResponse({ status: 404 }), { notFound: 'No existe.' })).toBe(
      'No existe.',
    );
  });
});
