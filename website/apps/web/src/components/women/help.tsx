'use client';
import type { Page, SupportCaseView } from '@nasj/contracts';
import { CheckCircle2, MessageCircle, Package, Send, Wallet } from 'lucide-react';
import { useSearchParams } from 'next/navigation';
import { useState } from 'react';
import { useT } from '@/i18n/client';
import { msg } from '@/i18n/config';
import { apiFetch } from '@/lib/api';
import { useResource } from '../workspace-ui';
import { useDates } from './women-ui';
import styles from './women.module.css';

// "Help from NASJ" for an artisane: pick what it is about, say it in a few words, send. It
// opens a support case for the NASJ team (no organization, so her association does not read
// it). Nasouj can prepare the same request from the chat.

export type HelpTopic = 'PAY' | 'ORDER' | 'OTHER';
const topics: { id: HelpTopic; label: string; icon: typeof Wallet }[] = [
  { id: 'PAY', label: msg('My money'), icon: Wallet },
  { id: 'ORDER', label: msg('An order'), icon: Package },
  { id: 'OTHER', label: msg('Something else'), icon: MessageCircle },
];
// The subject is for the NASJ team, who read the cases in English.
export const helpSubject: Record<HelpTopic, string> = {
  PAY: 'Artisane help: her pay',
  ORDER: 'Artisane help: an order',
  OTHER: 'Artisane help',
};
const status: Record<SupportCaseView['status'], string> = {
  OPEN: msg('Sent'),
  IN_PROGRESS: msg('NASJ is on it'),
  RESOLVED: msg('Answered'),
};

/** Sends her request; the chat's help card uses it too. */
export function sendHelp(topic: HelpTopic, text: string) {
  return apiFetch<SupportCaseView>('/api/v1/support/cases', {
    method: 'POST',
    body: { subject: helpSubject[topic], description: text.trim() },
  });
}

export function ArtisaneHelp() {
  const t = useT();
  const dates = useDates();
  const cases = useResource<Page<SupportCaseView>>('/api/v1/support/cases?page=1&pageSize=10');
  // "Talk to a person" in the chat opens this page with what she already wrote.
  const asked = useSearchParams().get('text')?.slice(0, 1000) ?? '';
  const [topic, setTopic] = useState<HelpTopic | null>(asked ? 'OTHER' : null);
  const [text, setText] = useState(asked);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [sent, setSent] = useState(false);

  const send = async () => {
    if (!topic) return;
    if (text.trim().length < 10) {
      setError(t('Write a little more, please.'));
      return;
    }
    setBusy(true);
    setError('');
    try {
      await sendHelp(topic, text);
      setSent(true);
      setTopic(null);
      setText('');
      await cases.reload();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : t('Something went wrong.'));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className={styles.page}>
      <header className={styles.hello}>
        <h1>{t('Help from NASJ')}</h1>
        <p>{t('What is it about?')}</p>
      </header>

      {sent && (
        <div className={styles.state} role="status">
          <span className={styles.stateIcon}>
            <CheckCircle2 size={28} aria-hidden />
          </span>
          <div>
            <strong>{t('Sent')}</strong>
            <small>{t('NASJ will answer you soon.')}</small>
          </div>
        </div>
      )}

      <div className={styles.bigChoices}>
        {topics.map(({ id, label, icon: Icon }) => (
          <button
            key={id}
            type="button"
            className={styles.bigChoice}
            aria-pressed={topic === id}
            onClick={() => {
              setTopic(id);
              setSent(false);
            }}
          >
            <Icon size={28} aria-hidden /> {t(label)}
          </button>
        ))}
      </div>

      {topic && (
        <section className={styles.section}>
          <label htmlFor="help-text">
            <strong>{t('Tell us in a few words')}</strong>
          </label>
          <textarea
            id="help-text"
            className={styles.textarea}
            value={text}
            maxLength={1000}
            onChange={(event) => setText(event.target.value)}
          />
          {error && (
            <p className={styles.error} role="alert">
              {error}
            </p>
          )}
          <button type="button" className={styles.yes} disabled={busy} onClick={send}>
            <Send size={20} aria-hidden /> {t('Send')}
          </button>
        </section>
      )}

      {cases.data && cases.data.items.length > 0 && (
        <section className={styles.section}>
          <h2>{t('My requests')}</h2>
          <ul className={styles.doneList}>
            {cases.data.items.map((c) => (
              <li key={c.id}>
                <span>{c.description.slice(0, 80)}</span>
                <small>
                  {dates.day(c.createdAt)} · {t(status[c.status])}
                  {c.resolution ? ` · ${c.resolution}` : ''}
                </small>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
