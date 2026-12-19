export const categories: string[];
export function suggest(reply: string): string[];
export function indiaToday(now?: Date): string;
export function timing(due: string, today?: string): string;
export function validContact(address: string): boolean;
export function mailLink(address: string, subject: string, body: string): string;
