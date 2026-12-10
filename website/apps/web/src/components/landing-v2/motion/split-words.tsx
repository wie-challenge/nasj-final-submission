import { Fragment } from 'react';
import styles from '../landing-v2.module.css';

/**
 * Splits text into word spans for masked reveals. Never splits inside a word, so Arabic
 * letters keep their joining forms and ligatures. Lines are separated with `\n`.
 * Screen readers read the text normally; the spans carry no extra semantics.
 */
export function SplitWords({ text }: { text: string }) {
  const lines = text.split('\n');
  return (
    <>
      {lines.map((line, lineIndex) => (
        <span key={line} className={styles.splitLine}>
          {line.split(' ').map((word, wordIndex, words) => (
            // The space sits outside the inline-block mask, where it cannot collapse.
            <Fragment key={`${word}-${wordIndex.toString()}`}>
              <span className={styles.splitMask}>
                <span className={styles.splitWord} data-split-word>
                  {word}
                </span>
              </span>
              {wordIndex < words.length - 1 ? ' ' : null}
            </Fragment>
          ))}
          {lineIndex < lines.length - 1 ? ' ' : null}
        </span>
      ))}
    </>
  );
}
