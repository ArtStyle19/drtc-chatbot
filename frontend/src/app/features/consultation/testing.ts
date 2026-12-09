/** Fixtures of the consultation specs: the shapes the backend sends, written once. */
import {
  AbstentionEvent,
  AbstentionReason,
  AnswerEvent,
  ConsultationSource,
} from '../../core/api/models';

export const SOURCE: ConsultationSource = {
  id: 'E1',
  citation: 'D.S. N.° 017-2009-MTC, art. 70',
  citation_formal:
    'Decreto Supremo N.° 017-2009-MTC, art. 70. Edición: 2017 (edición no verificada frente a la fuente oficial).',
  instrument_id: 'ds-017-2009-mtc',
  instrument_short_name: 'RENAT',
  version_id: 'ds-017-2009-mtc@2017-01',
  edition_label: 'Edición 2017',
  verification_status: 'unverified',
  may_be_presented_as_current: false,
  path: 'articulo:70',
  unit_path: 'articulo:70',
  page_start: 41,
  page_end: 41,
  review_warnings: [],
  role: 'support',
};

export const ANSWER: AnswerEvent = {
  type: 'answer',
  outcome: 'answer',
  request_id: 'abc',
  redactions: [{ kind: 'dni', count: 1 }],
  sources: [SOURCE],
  answer: {
    sections: {
      conclusion: [
        {
          text: 'La habilitación se cancela por incumplir las condiciones técnicas.',
          kind: 'rule',
          citations: [{ source_id: 'E1', quote: 'se cancela por el incumplimiento' }],
        },
      ],
      legal_basis: [],
      analysis: [
        {
          text: 'Conviene revisar las condiciones del vehículo.',
          kind: 'recommendation',
          citations: [{ source_id: 'E1', quote: null }],
        },
      ],
      exceptions_and_limits: [],
    },
    omitted_claims: 2,
    validity_statement: 'Las ediciones citadas no están verificadas: no se presenta como vigente.',
    evidence_state: { cited: 1, verified_current: 0, unverified: 1 },
    disclaimer: 'Herramienta orientativa: no constituye opinión legal oficial de la DRTC Puno.',
  },
  abstention: null,
  generator: { provider: 'fake', model: 'extractive-demo', demo: true },
};

export function abstention(
  reason: AbstentionReason,
  message = 'Mensaje de la causa.',
): AbstentionEvent {
  return {
    type: 'abstention',
    outcome: 'abstention',
    request_id: 'abc',
    redactions: [],
    sources: [{ ...SOURCE, role: 'related' }],
    answer: null,
    abstention: { reason, message, missing_information: null },
    generator: { provider: 'gemini', model: 'm', demo: false },
  };
}
