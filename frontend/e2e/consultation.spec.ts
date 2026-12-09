import AxeBuilder from '@axe-core/playwright';
import { expect, Page, test } from '@playwright/test';

import { followUp, QUESTION, rateLimited, StreamName, streams } from './fixtures/consultation';
import { instrumentsResponse } from './fixtures/instruments';

const useRealApi = process.env['E2E_REAL_API'] === '1';
const STREAM_URL = '**/api/v1/consultations/stream';

/** What the page sent to the stream route: the body and the address, to prove the question is never in the URL. */
interface Sent {
  readonly bodies: string[];
  readonly urls: string[];
}

async function mockConsultation(page: Page, name: StreamName): Promise<Sent> {
  const sent: { bodies: string[]; urls: string[] } = { bodies: [], urls: [] };
  await page.route('**/api/v1/instruments', (route) =>
    route.fulfill({ json: instrumentsResponse }),
  );
  await page.route(STREAM_URL, (route) => {
    sent.bodies.push(route.request().postData() ?? '');
    sent.urls.push(route.request().url());
    // One chunk: `route.fulfill` cannot deliver by stages, that is checked against the real backend below.
    return route.fulfill({
      status: 200,
      contentType: 'text/event-stream',
      headers: { 'cache-control': 'no-cache' },
      body: streams[name],
    });
  });
  return sent;
}

async function ask(page: Page, question = QUESTION): Promise<void> {
  await page.goto('/consultas');
  await page.getByLabel('Su pregunta').fill(question);
  await page.getByRole('button', { name: 'Preguntar' }).click();
}

async function expectNoSeriousViolations(page: Page): Promise<void> {
  const results = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'])
    .analyze();
  const serious = results.violations.filter((v) =>
    ['serious', 'critical'].includes(v.impact ?? ''),
  );
  expect(serious, JSON.stringify(serious, null, 2)).toEqual([]);
}

async function expectNoHorizontalScroll(page: Page): Promise<void> {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(0);
}

const ABSTENTIONS: readonly { name: StreamName; title: string; related: boolean }[] = [
  { name: 'outOfScope', title: 'Fuera del alcance de las normas cargadas', related: false },
  {
    name: 'insufficientEvidence',
    title: 'No hay disposiciones que respalden una respuesta',
    related: false,
  },
  { name: 'unsupportedClaims', title: 'No se pudo comprobar la respuesta', related: false },
  {
    name: 'searchDegraded',
    title: 'La búsqueda por significado no está disponible',
    related: true,
  },
  { name: 'providerFailed', title: 'El servicio de respuestas no está disponible', related: true },
];

test.describe('Consultas (spec 005)', () => {
  test.skip(useRealApi, 'Mocked scenarios; the real backend has its own block at the end');

  test('the page asks nothing until the person decides and has a calm first screen', async ({
    page,
  }) => {
    const sent = await mockConsultation(page, 'answer');
    await page.goto('/consultas');

    await expect(
      page.getByRole('heading', { level: 1, name: 'Pregunte sobre la normativa de transporte' }),
    ).toBeVisible();
    await page.getByLabel('Su pregunta').pressSequentially('mi vecino Pedro DNI 45678912');

    expect(sent.bodies).toHaveLength(0);
    await expect(page.getByText('no los nombres')).toBeVisible();
    await expectNoSeriousViolations(page);
  });

  test('an answer: quotes next to the server citations, the validity sentence, focus on the result', async ({
    page,
  }) => {
    const sent = await mockConsultation(page, 'answer');
    await ask(page, `${QUESTION} Mi DNI es 45678912`);

    const heading = page.getByRole('heading', { level: 2, name: 'Respuesta' });
    await expect(heading).toBeVisible();
    await expect(heading).toBeFocused();
    await expect(page).toHaveTitle('Respuesta · Consultas · DRTC Puno');
    await expect(page.locator('drtc-answer-card q').first()).toContainText(
      'La habilitación de un vehículo',
    );
    await expect(page.locator('drtc-answer-card')).toContainText('D.S. N.° 017-2009-MTC, art. 70');
    await expect(page.locator('drtc-answer-card')).not.toContainText(/\bE\d+\b/);
    await expect(page.getByText('no se presenta como vigente').first()).toBeVisible();
    await expect(page.getByText('Modo demostración')).toBeVisible();
    await expect(page.getByText('Se ocultó 1 dato personal (DNI)')).toBeVisible();
    await expect(page.getByText(/\d+\s?%/)).toHaveCount(0); // never a confidence figure
    await expect(
      page.getByRole('link', { name: /D\.S\. N\.° 017-2009-MTC, art\. 70/ }).first(),
    ).toHaveAttribute('href', /\/biblioteca\/ds-017-2009-mtc\?p=articulo(%3A|:)70/);

    // The question travels in the body, never in the address.
    expect(sent.bodies).toHaveLength(1);
    expect(JSON.parse(sent.bodies[0])).toEqual({
      question: `${QUESTION} Mi DNI es 45678912`,
      history: [],
      standalone: false,
    });
    expect(sent.urls[0]).not.toContain('45678912');
    expect(decodeURIComponent(sent.urls[0])).not.toContain('habilitación');
    expect(page.url()).not.toContain('habilitaci');
    await expectNoSeriousViolations(page);
  });

  test('a partial answer says how many claims were left out', async ({ page }) => {
    await mockConsultation(page, 'partial');
    await ask(page);

    await expect(page.getByText('Se omitió 1 afirmación que no se pudo respaldar')).toBeVisible();
    await expectNoSeriousViolations(page);
  });

  for (const { name, title, related } of ABSTENTIONS) {
    test(`abstention «${title}» has its own text and next step`, async ({ page }) => {
      await mockConsultation(page, name);
      await ask(page);

      const heading = page.getByRole('heading', { level: 2, name: title });
      await expect(heading).toBeVisible();
      await expect(heading).toBeFocused();
      await expect(page).toHaveTitle('Sin respuesta · Consultas · DRTC Puno');
      await expect(page.getByText('no respaldan una respuesta')).toHaveCount(related ? 1 : 0);
      await expect(page.getByRole('button', { name: 'Reintentar' })).toHaveCount(related ? 1 : 0);
      await expect(page.getByRole('link', { name: 'Buscar en el texto' })).toBeVisible();
      await expectNoSeriousViolations(page);
    });
  }

  async function goToSearch(page: Page): Promise<void> {
    await page.route(/\/api\/v1\/lookup/, (route) =>
      route.fulfill({
        json: {
          status: 'unrecognized',
          query: '',
          message: '',
          reference: null,
          norms: [],
          total: 0,
          hits: [],
          ignored_text: null,
        },
      }),
    );
    await page.getByRole('link', { name: 'Buscar en el texto' }).click();
    await expect(page).toHaveURL(/\/buscar$/);
  }

  test('«Buscar en el texto» after an abstention fills the field without putting the question in the address', async ({
    page,
  }) => {
    await mockConsultation(page, 'outOfScope');
    await ask(page);

    await goToSearch(page);

    await expect(page.getByLabel('¿Qué quiere encontrar?')).toHaveValue(QUESTION.slice(0, 300));
  });

  test('personal data is never carried over to the search, which would not mask it', async ({
    page,
  }) => {
    await mockConsultation(page, 'outOfScopeWithDni');
    await ask(page, `${QUESTION} DNI 45678912`);
    await expect(page.getByText('Se ocultó 1 dato personal (DNI)')).toBeVisible();

    await goToSearch(page);

    await expect(page.getByLabel('¿Qué quiere encontrar?')).toHaveValue('');
    expect(await page.evaluate(() => JSON.stringify(history.state))).not.toContain('45678912');
  });

  test('«Copiar cita» copies the formal citation: edition and verification status included', async ({
    page,
    context,
  }) => {
    await context.grantPermissions(['clipboard-read', 'clipboard-write']);
    await mockConsultation(page, 'answer');
    await ask(page);

    await page
      .locator('drtc-answer-card drtc-citation-chip')
      .first()
      .getByRole('button', { name: /^Copiar cita/ })
      .click();

    const copied = await page.evaluate(() => navigator.clipboard.readText());
    expect(copied).toContain('Decreto Supremo N.° 017-2009-MTC');
    expect(copied).toContain('no verificada frente a la fuente oficial');
    expect(copied).toContain('Fuente:');
  });

  test('an error of the stream is a calm alert with a retry', async ({ page }) => {
    await mockConsultation(page, 'error');
    await ask(page);

    await expect(page.getByRole('alert')).toContainText('error inesperado');
    await expect(page.getByRole('alert').getByRole('button', { name: 'Reintentar' })).toBeVisible();
    await expectNoSeriousViolations(page);
  });

  test('a rate limit answered before the stream opens is shown in Spanish, with a retry', async ({
    page,
  }) => {
    await page.route('**/api/v1/instruments', (route) =>
      route.fulfill({ json: instrumentsResponse }),
    );
    await page.route(STREAM_URL, (route) =>
      route.fulfill({
        status: 429,
        contentType: 'application/problem+json',
        headers: { 'retry-after': '42' },
        json: rateLimited,
      }),
    );
    await ask(page);

    await expect(page.getByRole('alert')).toContainText('demasiadas consultas seguidas');
    await expectNoSeriousViolations(page);
  });

  test('the whole flow works with the keyboard and the focus lands on the result', async ({
    page,
  }) => {
    await mockConsultation(page, 'answer');
    await page.goto('/consultas');

    await page.getByLabel('Su pregunta').focus();
    await page.keyboard.type(QUESTION);
    await page.keyboard.press('Tab');
    await expect(page.getByRole('button', { name: 'Preguntar' })).toBeFocused();
    await page.keyboard.press('Enter');

    await expect(page.getByRole('heading', { level: 2, name: 'Respuesta' })).toBeFocused();
  });

  test.describe('on a phone', () => {
    test.use({ viewport: { width: 375, height: 740 } });

    for (const name of ['answer', 'providerFailed', 'outOfScope'] as const) {
      test(`${name}: nothing overflows and axe finds no serious violation`, async ({ page }) => {
        await mockConsultation(page, name);
        await ask(page);

        await expect(page.locator('drtc-answer-card, drtc-abstention-notice')).toBeVisible();
        await expectNoHorizontalScroll(page);
        await expectNoSeriousViolations(page);
      });
    }
  });
});

/** Each request gets the next captured stream: a conversation, turn by turn. */
async function mockConversation(page: Page, names: readonly StreamName[]): Promise<Sent> {
  const sent: { bodies: string[]; urls: string[] } = { bodies: [], urls: [] };
  await page.route('**/api/v1/instruments', (route) =>
    route.fulfill({ json: instrumentsResponse }),
  );
  await page.route(STREAM_URL, (route) => {
    sent.bodies.push(route.request().postData() ?? '');
    sent.urls.push(route.request().url());
    const name = names[Math.min(sent.bodies.length - 1, names.length - 1)];
    return route.fulfill({
      status: 200,
      contentType: 'text/event-stream',
      headers: { 'cache-control': 'no-cache' },
      body: streams[name],
    });
  });
  return sent;
}

async function askNext(page: Page, question: string): Promise<void> {
  await page.getByRole('textbox').fill(question);
  await page.getByRole('button', { name: 'Preguntar' }).click();
}

test.describe('Preguntas de seguimiento (spec 006)', () => {
  test.skip(useRealApi, 'Mocked scenarios; the real backend has its own block at the end');

  test('a follow-up goes with the conversation and the screen says how it was understood', async ({
    page,
  }) => {
    const sent = await mockConversation(page, ['answer', 'followUp']);
    await ask(page);
    await expect(page.getByRole('heading', { level: 2, name: 'Respuesta' })).toBeFocused();

    await askNext(page, followUp.question);

    await expect(page.getByText(/Entendí su pregunta como:/)).toContainText(
      '¿Se puede apelar la cancelación de la habilitación',
    );
    await expect(page.locator('.thread > li')).toHaveCount(2);
    await expect(page.getByRole('heading', { level: 2, name: 'Respuesta' }).last()).toBeFocused();
    const body = JSON.parse(sent.bodies[1]) as { history: { question: string }[] };
    expect(body.history).toHaveLength(1);
    expect(body.history[0].question).toContain('¿Cuándo se cancela la habilitación');
    expect(sent.urls[1]).not.toContain('apelar');
    await expectNoSeriousViolations(page);
  });

  test('when the rewrite cannot be used it says so and the answer still comes', async ({
    page,
  }) => {
    await mockConversation(page, ['answer', 'followUpCombined']);
    await ask(page);
    await askNext(page, followUp.question);

    await expect(page.getByText(/No pude reformular su pregunta/)).toBeVisible();
    await expect(page.locator('.thread > li').last().locator('drtc-answer-card')).toBeVisible();
    await expectNoSeriousViolations(page);
  });

  test('«Corregir» puts the complete question in the box and it is sent as written', async ({
    page,
  }) => {
    const sent = await mockConversation(page, ['answer', 'followUp', 'answer']);
    await ask(page);
    await askNext(page, followUp.question);

    await page.getByRole('button', { name: 'Corregir cómo se entendió' }).click();
    const box = page.getByRole('textbox');
    await expect(box).toBeFocused();
    await expect(box).toHaveValue(/¿Se puede apelar la cancelación/);
    await page.keyboard.press('End');
    await page.keyboard.type(' por la DRTC');
    await page.getByRole('button', { name: 'Preguntar' }).click();

    await expect(page.locator('.thread > li')).toHaveCount(3);
    expect(JSON.parse(sent.bodies[2])).toMatchObject({ standalone: true });
  });

  test('a reload keeps the conversation of the tab and «Nueva conversación» forgets it', async ({
    page,
  }) => {
    await mockConversation(page, ['answer']);
    await ask(page);
    await expect(page.locator('.thread > li')).toHaveCount(1);

    await page.reload();
    await expect(page.locator('.thread > li')).toHaveCount(1);
    const stored = await page.evaluate(() => sessionStorage.getItem('drtc-chatbot.conversation'));
    expect(stored).not.toContain('45678912');
    expect(await page.evaluate(() => localStorage.getItem('drtc-chatbot.conversation'))).toBeNull();

    await page.getByRole('button', { name: 'Nueva conversación' }).click();
    await expect(page.locator('.thread')).toHaveCount(0);
    await expect(page.getByRole('textbox')).toBeFocused();
  });

  test('a new tab starts with no conversation', async ({ page, context }) => {
    await mockConversation(page, ['answer']);
    await ask(page);
    await expect(page.locator('.thread > li')).toHaveCount(1);

    const other = await context.newPage();
    await other.route('**/api/v1/instruments', (route) =>
      route.fulfill({ json: instrumentsResponse }),
    );
    await other.goto('/consultas');

    await expect(other.getByRole('heading', { level: 1 })).toBeVisible();
    await expect(other.locator('.thread')).toHaveCount(0);
  });

  test.describe('on a phone', () => {
    test.use({ viewport: { width: 375, height: 740 } });

    test('a conversation does not overflow and axe finds no serious violation', async ({
      page,
    }) => {
      await mockConversation(page, ['answer', 'followUpCombined']);
      await ask(page);
      await askNext(page, followUp.question);

      await expect(page.locator('.thread > li')).toHaveCount(2);
      await expectNoHorizontalScroll(page);
      await expectNoSeriousViolations(page);
    });
  });
});

test.describe('Votos (spec 006)', () => {
  test.skip(useRealApi, 'Mocked scenarios; the real backend has its own block at the end');

  async function mockVotes(page: Page, status = 200): Promise<string[]> {
    const votes: string[] = [];
    await page.route('**/api/v1/consultations/feedback', (route) => {
      votes.push(route.request().postData() ?? '');
      const body = JSON.parse(route.request().postData() ?? '{}') as Record<string, unknown>;
      return status === 200
        ? route.fulfill({
            json: {
              rating: body['rating'],
              reason: body['reason'] ?? null,
              changeable_until: '2026-12-05T15:00:00Z',
            },
          })
        : route.fulfill({
            status,
            contentType: 'application/problem+json',
            json: { status, code: 'receipt_expired', detail: 'Ya no se puede votar.' },
          });
    });
    return votes;
  }

  test('👍 is one click and 👎 asks a reason; only the receipt and codes are sent', async ({
    page,
  }) => {
    await mockConsultation(page, 'answer');
    const votes = await mockVotes(page);
    await ask(page, `${QUESTION} Mi DNI es 45678912`);

    await page.getByRole('button', { name: 'Sí' }).click();
    await expect(
      page.getByRole('status').filter({ hasText: 'su voto quedó registrado' }),
    ).toBeVisible();
    await expect(page.getByRole('button', { name: 'Sí' })).toHaveAttribute('aria-pressed', 'true');

    await page.getByRole('button', { name: 'No' }).click();
    await page.getByRole('radio', { name: 'La cita no respalda lo que dice' }).check();
    await expectNoSeriousViolations(page);
    await page.getByRole('button', { name: 'Enviar' }).click();
    await expect(page.getByRole('button', { name: 'No' })).toHaveAttribute('aria-pressed', 'true');

    expect(votes).toHaveLength(2);
    for (const vote of votes) {
      const sent = JSON.parse(vote) as Record<string, unknown>;
      expect(Object.keys(sent).sort()).toEqual(['rating', 'reason', 'receipt']);
      expect(vote).not.toContain('45678912');
      expect(vote).not.toContain('habilitación');
    }
    expect(JSON.parse(votes[1])).toMatchObject({ rating: 'down', reason: 'citation_wrong' });
  });

  test('an abstention can be voted with its own reasons', async ({ page }) => {
    await mockConsultation(page, 'outOfScope');
    await mockVotes(page);
    await ask(page);

    await page.getByRole('button', { name: 'No' }).click();
    await expect(
      page.getByRole('radio', { name: 'No respondió, pero la norma sí lo trata' }),
    ).toBeVisible();
    await expect(page.getByRole('radio', { name: 'La cita no respalda lo que dice' })).toHaveCount(
      0,
    );
  });

  test('an expired result says it can no longer be voted', async ({ page }) => {
    await mockConsultation(page, 'answer');
    await mockVotes(page, 422);
    await ask(page);

    await page.getByRole('button', { name: 'Sí' }).click();

    await expect(page.getByText('pasaron más de 24 horas')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Sí' })).toBeDisabled();
  });
});

test.describe('Consultas contra el backend real', () => {
  // cd backend && uv run python -m tests.support.demo_server --port 8000 --delay 3   (test database)
  test.skip(!useRealApi, 'Needs E2E_REAL_API=1 and the demo backend (tests.support.demo_server)');

  test('the stages arrive one by one and the validated answer cites the real corpus', async ({
    page,
  }) => {
    await ask(page);

    // While the answer is still being written, the stage and the sources are already on the screen:
    // this is what proves the stream arrives incrementally through the browser and the proxy.
    await expect(page.locator('drtc-stage-progress li[data-state="current"]')).toHaveText(
      'Redactando la respuesta',
      { timeout: 30_000 },
    );
    await expect(page.locator('drtc-sources-list drtc-citation-chip').first()).toBeVisible();
    await expect(page.locator('drtc-answer-card')).toHaveCount(0);

    await expect(page.getByRole('heading', { level: 2, name: 'Respuesta' })).toBeFocused({
      timeout: 30_000,
    });
    await expect(page.locator('drtc-answer-card q').first()).toBeVisible();
    await expect(page.locator('drtc-answer-card drtc-citation-chip a').first()).toHaveAttribute(
      'href',
      /\/biblioteca\/(ley-27181|ds-017-2009-mtc|tuo-ley-27444)\?p=/,
    );
    await expect(page.getByText('Modo demostración')).toBeVisible();
    await expectNoSeriousViolations(page);

    // Spec 006: a follow-up goes with the conversation, and a vote reaches the real table.
    await page.getByRole('button', { name: 'Sí' }).click();
    await expect(page.getByText('su voto quedó registrado')).toBeVisible();
    await askNext(page, '¿Y se puede apelar?');
    await expect(page.getByText(/Entendí su pregunta como:/)).toContainText('sobre:', {
      timeout: 30_000,
    });
    await expect(page.locator('.thread > li')).toHaveCount(2, { timeout: 30_000 });
    await expectNoSeriousViolations(page);
  });
});
