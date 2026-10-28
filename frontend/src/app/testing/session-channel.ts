import { SessionChannel } from '../session-sync';

// Stands in for the browser's BroadcastChannel: what this tab sends is kept, and `receive` is what another
// tab's message looks like from here.
export class FakeSessionChannel implements SessionChannel {
  readonly sent: unknown[] = [];
  closed = false;
  onmessage: ((e: MessageEvent) => void) | null = null;

  postMessage(message: unknown) {
    this.sent.push(message);
  }

  close() {
    this.closed = true;
  }

  receive(data: unknown) {
    this.onmessage?.(new MessageEvent('message', { data }));
  }
}
