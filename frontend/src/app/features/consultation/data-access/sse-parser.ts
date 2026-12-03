/** One server-sent event that carried data (comments and events without `data:` are not delivered). */
export interface SseMessage {
  readonly data: string;
}

/**
 * Incremental parser of a `text/event-stream` body (WHATWG HTML §9.2).
 *
 * `HttpClient` reports the response body AS IT GROWS (`partialText` is cumulative, not a delta), so it offers
 * two entry points: `push(chunk)` for a piece of text and `feedAccumulated(whole)` for the whole text so far
 * (only what is new is parsed). It is pure — no DOM, no timers — and tolerant of any split: in the middle
 * of a line, between `\r` and `\n`, or in the middle of a multi-byte character that already arrived decoded.
 *
 * An event is dispatched at its blank line; `finish()` dispatches a last event the stream ended without
 * closing (the server always closes them, but a proxy may cut the connection).
 */
export class SseParser {
  private buffer = '';
  private seen = 0;
  private data: string[] = [];

  /** Parses what is new in the accumulated text (what `partialText` gives) and returns the complete events. */
  feedAccumulated(whole: string): SseMessage[] {
    const fresh = whole.slice(this.seen);
    this.seen = whole.length;
    return this.push(fresh);
  }

  push(chunk: string): SseMessage[] {
    this.buffer += chunk;
    const messages: SseMessage[] = [];
    let start = 0;
    for (;;) {
      const end = this.lineEnd(start);
      if (end === null) break;
      this.line(this.buffer.slice(start, end.stop), messages);
      start = end.next;
    }
    this.buffer = this.buffer.slice(start);
    return messages;
  }

  /** The stream ended: a line without its terminator and an event without its blank line still count. */
  finish(): SseMessage[] {
    const messages: SseMessage[] = [];
    if (this.buffer) this.line(this.buffer, messages);
    this.buffer = '';
    this.dispatch(messages);
    return messages;
  }

  /** Where the next complete line ends (`\n`, `\r\n` or `\r`), or null if it has not arrived yet. */
  private lineEnd(from: number): { stop: number; next: number } | null {
    for (let index = from; index < this.buffer.length; index++) {
      const char = this.buffer[index];
      if (char === '\n') return { stop: index, next: index + 1 };
      if (char === '\r') {
        if (index + 1 === this.buffer.length) return null; // maybe the first half of \r\n
        return { stop: index, next: this.buffer[index + 1] === '\n' ? index + 2 : index + 1 };
      }
    }
    return null;
  }

  private line(line: string, messages: SseMessage[]): void {
    if (line === '') {
      this.dispatch(messages);
    } else if (!line.startsWith(':')) {
      const colon = line.indexOf(':');
      const field = colon === -1 ? line : line.slice(0, colon);
      let value = colon === -1 ? '' : line.slice(colon + 1);
      if (value.startsWith(' ')) value = value.slice(1);
      if (field === 'data') this.data.push(value);
      // `event`, `id` and `retry` are not used: the events carry their own `type` inside the JSON.
    }
  }

  private dispatch(messages: SseMessage[]): void {
    if (this.data.length > 0) messages.push({ data: this.data.join('\n') });
    this.data = [];
  }
}
