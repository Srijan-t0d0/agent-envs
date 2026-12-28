/** The key of one message (or of the thread it starts) in App's lookup tables. */
export function messageKey(channel: string, ts: string): string {
  return JSON.stringify([channel, ts]);
}
