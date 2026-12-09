import { SseParser } from './sse-parser';

const STREAM =
  'data: {"type":"stage","stage":"searching"}\n\n' +
  ': keep-alive\n\n' +
  'data: {"type":"sources","sources":[]}\n\n' +
  'data: {"type":"answer","text":"campaña ñandú — «cita»"}\n\n';
const EXPECTED = [
  '{"type":"stage","stage":"searching"}',
  '{"type":"sources","sources":[]}',
  '{"type":"answer","text":"campaña ñandú — «cita»"}',
];

function parseInPieces(text: string, cuts: readonly number[]): string[] {
  const parser = new SseParser();
  const out: string[] = [];
  let from = 0;
  for (const cut of [...cuts, text.length]) {
    out.push(...parser.push(text.slice(from, cut)).map((m) => m.data));
    from = cut;
  }
  out.push(...parser.finish().map((m) => m.data));
  return out;
}

describe('SseParser', () => {
  it('parses a whole stream, skips the heartbeat comments and keeps non-ASCII text intact', () => {
    expect(parseInPieces(STREAM, [])).toEqual(EXPECTED);
  });

  it('gives the same events however the text is cut: every single split point', () => {
    for (let cut = 0; cut <= STREAM.length; cut++) {
      expect(parseInPieces(STREAM, [cut])).toEqual(EXPECTED);
    }
  });

  it('gives the same events with random cuts, a character at a time and with CRLF line ends', () => {
    let seed = 7;
    const random = () => (seed = (seed * 1103515245 + 12345) % 2 ** 31) / 2 ** 31;
    for (let round = 0; round < 200; round++) {
      const cuts = Array.from({ length: 1 + Math.floor(random() * 8) }, () =>
        Math.floor(random() * STREAM.length),
      ).sort((a, b) => a - b);
      expect(parseInPieces(STREAM, cuts)).toEqual(EXPECTED);
    }
    expect(
      parseInPieces(
        STREAM,
        [...STREAM].map((_, index) => index),
      ),
    ).toEqual(EXPECTED);

    const crlf = STREAM.replaceAll('\n', '\r\n');
    for (let cut = 0; cut <= crlf.length; cut++) {
      expect(parseInPieces(crlf, [cut])).toEqual(EXPECTED);
    }
    const cr = STREAM.replaceAll('\n', '\r');
    for (let cut = 0; cut <= cr.length; cut++) {
      expect(parseInPieces(cr, [cut])).toEqual(EXPECTED);
    }
  });

  it('joins several data lines of one event with a newline', () => {
    expect(parseInPieces('data: uno\ndata: dos\n\n', [])).toEqual(['uno\ndos']);
  });

  it('ignores an event without data and the fields it does not use', () => {
    expect(parseInPieces('event: ping\nid: 4\nretry: 100\n\ndata: x\nevent: y\n\n', [])).toEqual([
      'x',
    ]);
  });

  it('takes a data line with no colon as an empty value and drops one space after the colon', () => {
    // By the specification an empty `data` still dispatches an (empty) event; the consumer skips what is not JSON.
    expect(parseInPieces('data\n\n', [])).toEqual(['']);
    expect(parseInPieces('data:sin espacio\n\ndata:  dos espacios\n\n', [])).toEqual([
      'sin espacio',
      ' dos espacios',
    ]);
  });

  it('delivers a last event that the stream closed without its blank line', () => {
    expect(parseInPieces('data: uno\n\ndata: dos', [])).toEqual(['uno', 'dos']);
    expect(parseInPieces('data: uno\n\ndata: dos\n', [])).toEqual(['uno', 'dos']);
  });

  it('parses only what is new when it is given the accumulated text (partialText)', () => {
    const parser = new SseParser();
    const delivered: string[] = [];
    let whole = '';
    for (const piece of ['data: {"type":"st', 'age"}\n\nda', 'ta: dos\n\n']) {
      whole += piece;
      delivered.push(...parser.feedAccumulated(whole).map((m) => m.data));
    }
    delivered.push(...parser.feedAccumulated(whole).map((m) => m.data)); // the same text again: nothing new

    expect(delivered).toEqual(['{"type":"stage"}', 'dos']);
    expect(parser.finish()).toEqual([]);
  });
});
