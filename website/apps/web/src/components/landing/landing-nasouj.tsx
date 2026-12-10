'use client';
import { useState } from 'react';
import Image from 'next/image';
import { nasoujArt } from '@/components/assistant/nasouj-assets';
import { nasoujTopics, type NasoujRole } from '@/components/assistant/nasouj-demo-replies';
import styles from '@/app/landing.module.css';
import { useI18n } from '@/i18n/client';
import { msg } from '@/i18n/config';

const roles: { id: NasoujRole; label: string; pose: string }[] = [
  { id: 'buyer', label: msg('Company'), pose: nasoujArt.poses.wave },
  { id: 'association', label: msg('Association'), pose: nasoujArt.poses.celebrate },
  { id: 'coordinator', label: msg('NASJ team'), pose: nasoujArt.poses.wink },
];

export function LandingNasouj() {
  const [role, setRole] = useState<NasoujRole>('buyer');
  // Nasouj answers in the language chosen for the whole site.
  const { locale, t } = useI18n();
  const active = roles.find((item) => item.id === role) ?? roles[0];
  const topic = nasoujTopics[role][0];
  return (
    <div className={styles.nasoujLive}>
      <Image
        key={active.pose}
        className={styles.nasoujPose}
        src={active.pose}
        alt={t('Nasouj, a plush woven robot wearing a green scarf')}
        width={437}
        height={584}
      />
      <div className={styles.nasoujChat} data-ui>
        <fieldset className={styles.choice}>
          <legend>{t('I am a')}</legend>
          <div>
            {roles.map((item) => (
              <button
                key={item.id}
                type="button"
                aria-pressed={role === item.id}
                onClick={() => setRole(item.id)}
              >
                {t(item.label)}
              </button>
            ))}
          </div>
        </fieldset>
        <div className={styles.nasoujAnswer} aria-live="polite">
          <p className={styles.nasoujQuestion}>{topic.question[locale]}</p>
          <p>{topic.answer[locale]}</p>
        </div>
      </div>
    </div>
  );
}
