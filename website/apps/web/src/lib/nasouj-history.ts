import type { AssistantChat } from '@nasj/contracts';

// Saved Nasouj conversations: in this browser only (localStorage), per signed-in user, never
// on the server. The user can switch saving off, which deletes them. Action cards are never
// saved: a proposal is confirmed in the chat where it was made, or not at all.

export type SavedMessage = {
  id: number;
  from: 'user' | 'nasouj';
  text: string;
  file?: string;
  image?: string; // a gift idea image; the server keeps it 24 hours
  guide?: boolean;
};
export type Conversation = {
  id: string;
  title: string;
  updatedAt: number;
  messages: SavedMessage[];
  history: AssistantChat['messages']; // what Nasouj reads as context
};

const MAX_CONVERSATIONS = 30;
const MAX_MESSAGES = 60;
const key = (userId: string) => `nasouj:conversations:${userId}`;
const settingKey = (userId: string) => `nasouj:keep:${userId}`;

function storage(): Storage | null {
  try {
    return typeof window === 'undefined' ? null : window.localStorage;
  } catch {
    return null; // blocked by the browser's privacy settings
  }
}

/** Saving is on unless the user switched it off. */
export function keepConversations(userId: string): boolean {
  return storage()?.getItem(settingKey(userId)) !== 'off';
}

export function setKeepConversations(userId: string, keep: boolean) {
  const store = storage();
  if (!store) return;
  store.setItem(settingKey(userId), keep ? 'on' : 'off');
  if (!keep) store.removeItem(key(userId));
}

export function loadConversations(userId: string): Conversation[] {
  const raw = storage()?.getItem(key(userId));
  if (!raw) return [];
  try {
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed
      .filter(
        (c): c is Conversation =>
          typeof c === 'object' &&
          c !== null &&
          typeof c.id === 'string' &&
          typeof c.title === 'string' &&
          typeof c.updatedAt === 'number' &&
          Array.isArray(c.messages) &&
          Array.isArray(c.history),
      )
      .sort((a, b) => b.updatedAt - a.updatedAt);
  } catch {
    return [];
  }
}

function write(userId: string, conversations: Conversation[]) {
  try {
    storage()?.setItem(key(userId), JSON.stringify(conversations.slice(0, MAX_CONVERSATIONS)));
  } catch {
    // Storage full: drop the oldest half and try once more.
    try {
      storage()?.setItem(
        key(userId),
        JSON.stringify(conversations.slice(0, MAX_CONVERSATIONS / 2)),
      );
    } catch {
      /* keep going without saving */
    }
  }
}

export function saveConversation(userId: string, conversation: Conversation): Conversation[] {
  if (!keepConversations(userId) || !conversation.messages.length) return loadConversations(userId);
  const trimmed: Conversation = {
    ...conversation,
    messages: conversation.messages.slice(-MAX_MESSAGES),
  };
  const all = [trimmed, ...loadConversations(userId).filter((c) => c.id !== conversation.id)];
  write(userId, all);
  return all.slice(0, MAX_CONVERSATIONS);
}

export function deleteConversation(userId: string, id: string): Conversation[] {
  const rest = loadConversations(userId).filter((c) => c.id !== id);
  write(userId, rest);
  return rest;
}

export const titleOf = (text: string) => {
  const line = text.replace(/\s+/g, ' ').trim();
  return line.length > 60 ? `${line.slice(0, 59)}…` : line;
};
