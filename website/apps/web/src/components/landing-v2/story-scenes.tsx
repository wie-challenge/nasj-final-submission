import { useT } from '@/i18n/client';
import { msg } from '@/i18n/config';
import { QrCode } from 'lucide-react';
import Image from 'next/image';
import styles from './landing-v2.module.css';

/**
 * The five photographic scenes of the journey, stacked in one sticky stage. Purely visual:
 * the chapter text beside it carries the narrative for assistive technology, so the stage is
 * hidden from it. One product throughout: a NASJ gift set (palm basket + embroidered tote).
 * Everything shown is illustrative: the brief is a sample and no real order is depicted.
 */
export function StoryScenes() {
  const t = useT();
  return (
    <div className={styles.stage} aria-hidden="true">
      {/* 01 · Imagine — a worktable */}
      <div className={styles.scene} data-scene="0">
        <figure className={`${styles.fabric} ${styles.fabricA}`} data-item>
          <Image
            src="/marketplace/embroidered-cushion.jpg"
            alt=""
            fill
            sizes="16vw"
            loading="lazy"
          />
        </figure>
        <figure className={`${styles.fabric} ${styles.fabricB}`} data-item>
          <Image src="/marketplace/kilim-runner.jpg" alt="" fill sizes="12vw" loading="lazy" />
        </figure>
        <div className={styles.swatches} data-item>
          {[
            [msg('Forest'), 'var(--forest)'],
            [msg('Gold thread'), 'var(--gold-field)'],
            [msg('Terracotta'), 'var(--terracotta-field)'],
            [msg('Cream'), 'var(--ivory)'],
          ].map(([name, color]) => (
            <span key={name} className={styles.swatch}>
              <span style={{ background: color }} />
              {t(name)}
            </span>
          ))}
        </div>
        <figure className={styles.polaroid} data-item>
          <span className={styles.polaroidPhoto}>
            <Image src="/marketplace/gift-basket.jpg" alt="" fill sizes="16vw" loading="lazy" />
          </span>
          <figcaption>{t('Reference · palm basket')}</figcaption>
        </figure>
      </div>

      {/* 02 · Match — the people and their craft */}
      <div className={styles.scene} data-scene="1">
        <figure className={`${styles.mask} ${styles.matchMain}`} data-mask>
          <Image
            src="/brand/artisan-weaving.jpg"
            alt=""
            fill
            sizes="26vw"
            loading="lazy"
            data-zoom
          />
        </figure>
        <figure className={`${styles.mask} ${styles.matchSecond}`} data-mask>
          <Image
            src="/landing/workshop.jpg"
            alt=""
            fill
            sizes="14vw"
            loading="lazy"
            style={{ objectPosition: '50% 64%' }}
          />
        </figure>
        <p className={`${styles.sceneCaption} ${styles.captionOnLight}`} data-caption>
          <span>{t('Partner associations')}</span>
          {t('Artisanes who declared capacity for this craft.')}
        </p>
      </div>

      {/* 03 · Choose — concepts, one is chosen */}
      <div className={styles.scene} data-scene="2">
        <div className={styles.concepts}>
          <figure className={styles.concept} data-concept="other">
            <span className={styles.conceptPhoto}>
              <Image
                src="/marketplace/storage-basket.jpg"
                alt=""
                fill
                sizes="12vw"
                loading="lazy"
              />
            </span>
            <figcaption>{t('Lidded palm box')}</figcaption>
          </figure>
          <figure className={styles.concept} data-concept="chosen">
            <span className={styles.conceptPhoto}>
              <Image src="/marketplace/gift-basket.jpg" alt="" fill sizes="14vw" loading="lazy" />
            </span>
            <figcaption>{t('Palm basket + embroidered tote')}</figcaption>
          </figure>
          <figure className={styles.concept} data-concept="other">
            <span className={styles.conceptPhoto}>
              <Image src="/marketplace/kilim-runner.jpg" alt="" fill sizes="12vw" loading="lazy" />
            </span>
            <figcaption>{t('Woven runner')}</figcaption>
          </figure>
        </div>
        <p className={`${styles.sceneCaption} ${styles.captionOnLight}`} data-caption>
          <span>{t('Materials')}</span>
          {t('Palm leaf · cotton canvas · gold thread')}
        </p>
      </div>

      {/* 04 · Create — hands at work */}
      <div className={styles.scene} data-scene="3">
        <figure className={`${styles.mask} ${styles.createMain}`} data-mask="main">
          <Image
            src="/landing/embroidery.jpg"
            alt=""
            fill
            sizes="40vw"
            loading="lazy"
            data-zoom
            style={{ objectPosition: '42% 50%' }}
          />
        </figure>
        <figure className={`${styles.mask} ${styles.createDetail}`} data-mask="detail">
          <Image
            src="/marketplace/embroidered-cushion.jpg"
            alt=""
            fill
            sizes="14vw"
            loading="lazy"
          />
        </figure>
        <p className={`${styles.sceneCaption} ${styles.captionOnPhoto}`} data-caption>
          <span>{t('Made by hand')}</span>
          {t('Each batch recorded and quality checked.')}
        </p>
      </div>

      {/* 05 · Deliver — the finished set and its story */}
      <div className={styles.scene} data-scene="4">
        <figure className={`${styles.mask} ${styles.deliverMain}`} data-mask>
          <Image
            src="/landing/nasj-gifting.jpg"
            alt=""
            fill
            sizes="40vw"
            loading="lazy"
            data-zoom
            style={{ objectPosition: '50% 45%' }}
          />
        </figure>
        <div className={styles.storyTag} data-tag>
          <span className={styles.storyTagHole} />
          <span className={styles.storyTagLabel}>{t('The story behind this piece')}</span>
          <strong>{t('Made by hand in Tunisia')}</strong>
          <span className={styles.storyTagQr} data-qr>
            <QrCode size={44} strokeWidth={1.5} />
            <span>{t('Scan to meet the makers')}</span>
          </span>
        </div>
        <p
          className={`${styles.sceneCaption} ${styles.captionOnPhoto} ${styles.captionStart}`}
          data-caption
        >
          <span>{t('Delivered')}</span>
          {t('Receipt confirmed. The story travels with the gift.')}
        </p>
      </div>

      {/* The brief travels from the worktable into the next scenes as a small note. */}
      <div className={styles.brief} data-brief>
        <span className={styles.briefLabel}>{t('Design brief · sample')}</span>
        <strong>{t('Year-end gift set')}</strong>
        <dl>
          <div>
            <dt>{t('Quantity')}</dt>
            <dd>{t('120 sets')}</dd>
          </div>
          <div>
            <dt>{t('Delivery')}</dt>
            <dd>{t('Tunis · 6 weeks')}</dd>
          </div>
          <div>
            <dt>{t('Detail')}</dt>
            <dd>{t('Gold initials')}</dd>
          </div>
        </dl>
      </div>
    </div>
  );
}
