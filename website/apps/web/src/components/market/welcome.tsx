'use client';
import { useT } from '@/i18n/client';
import type {
  IdentityContext,
  OrganizationApplicationView,
  OrganizationDocumentPurpose,
} from '@nasj/contracts';
import {
  ArrowRight,
  Building2,
  HandHeart,
  Mail,
  UserRound,
  MapPin,
  Phone,
  FileText,
  Tag,
  Save,
  Info,
  UsersRound,
  ShoppingBag,
  ChartNoAxesCombined,
  Clock3,
  CircleCheck,
  CircleAlert,
} from 'lucide-react';
import Image from 'next/image';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { Button } from '../ui/button';
import { useId, useRef, useState } from 'react';
import { apiFetch, ApiError } from '@/lib/api';
import { nasoujArt } from '../assistant/nasouj-assets';
import { MfaSettings } from '../mfa-settings';
import { Label } from '../ui/label';
import { Modal } from '../ui/modal';
import { Textarea } from '../ui/textarea';
import {
  ActionForm,
  Input,
  ResourceState,
  text,
  useFieldError,
  useResource,
} from '../workspace-ui';
import { FileField, chosenFile, pdfPayload } from './market-ui';
import styles from './market.module.css';
import design from '../onboarding.module.css';
import { OnboardingStepper } from '../onboarding-stepper';
import { Weave } from '../brand';

type ApplicantType = 'BUYER_BUSINESS' | 'ASSOCIATION';

function ApplicationFields({
  company,
  org,
}: {
  company: boolean;
  org?: OrganizationApplicationView;
}) {
  const t = useT();
  const descriptionId = useId();
  const errors = useFieldError('description');
  return (
    <div className={design.formGrid}>
      <Input
        name="name"
        label={t('Legal organization name')}
        value={org?.name}
        minLength={2}
        maxLength={160}
        required
        placeholder={
          company ? t('e.g., Artisan Gifts Tunisia SARL') : t('e.g., Association El Amal')
        }
        icon={<Building2 size={21} />}
      />
      <Input
        name="registrationNumber"
        label={company ? t('Company registration number') : t('Association registration reference')}
        value={org?.registrationNumber}
        minLength={2}
        maxLength={80}
        required
        placeholder={company ? t('e.g., 1234567A') : t('e.g., AR-2026-0145')}
        icon={<FileText size={21} />}
      />
      <Input
        name="representativeName"
        label={t('Representative’s full name')}
        value={org?.representativeName}
        minLength={2}
        maxLength={120}
        required
        placeholder={company ? t('e.g., Amine Ben Youssef') : t('e.g., Fatma Ben Salem')}
        icon={<UserRound size={21} />}
        autoComplete="name"
      />
      <Input
        name="region"
        label={t('Region')}
        value={org?.region}
        maxLength={120}
        required
        placeholder={t('e.g., Tunis')}
        icon={<MapPin size={21} />}
        autoComplete="address-level1"
      />
      <Input
        name="contactEmail"
        label={t('Contact email')}
        type="email"
        value={org?.contactEmail}
        maxLength={254}
        required
        placeholder={t('e.g., contact@organization.tn')}
        icon={<Mail size={21} />}
        autoComplete="email"
      />
      <Input
        name="contactPhone"
        label={t('Phone (optional)')}
        type="tel"
        value={org?.contactPhone}
        maxLength={40}
        placeholder="+216 98 123 456"
        icon={<Phone size={21} />}
        autoComplete="tel"
      />
      <div className={`field ${design.descriptionField}`}>
        <Label htmlFor={descriptionId}>
          {t('What does the organization do?')}{' '}
          <span className="required-mark" aria-hidden="true" />
        </Label>
        <div className="input-wrap has-icon">
          <Tag className="field-icon" size={21} aria-hidden="true" />
          <Textarea
            id={descriptionId}
            name="description"
            rows={3}
            defaultValue={org?.description}
            minLength={10}
            maxLength={3000}
            placeholder={
              company
                ? t('Briefly describe your company’s activity (at least 10 characters).')
                : t(
                    'Briefly describe your association’s mission and activities (at least 10 characters).',
                  )
            }
            aria-invalid={errors.length > 0}
            aria-describedby={`${descriptionId}-hint${errors.length ? ` ${descriptionId}-error` : ''}`}
            required
          />
        </div>
        <span className="hint" id={`${descriptionId}-hint`}>
          {t('At least 10 characters.')} {t('Fields marked * are required.')}
        </span>
        {errors.length > 0 && (
          <p id={`${descriptionId}-error`} className="field-error">
            {errors.join(' ')}
          </p>
        )}
      </div>
    </div>
  );
}

const applicationDetails = (data: FormData) => ({
  name: text(data, 'name'),
  registrationNumber: text(data, 'registrationNumber'),
  representativeName: text(data, 'representativeName'),
  region: text(data, 'region'),
  description: text(data, 'description'),
  contactEmail: text(data, 'contactEmail'),
  contactPhone: text(data, 'contactPhone'),
});

function ApplicationDocument({
  organizationId,
  csrfToken,
  purpose,
  title,
  description,
  file,
  reload,
}: {
  organizationId: string;
  csrfToken: string;
  purpose: OrganizationDocumentPurpose;
  title: string;
  description: string;
  file: { filename: string; url: string } | null;
  reload: () => Promise<void>;
}) {
  const t = useT();
  return (
    <div>
      {file && (
        <p>
          {t('Saved PDF:')}{' '}
          <a href={file.url} target="_blank" rel="noreferrer">
            {file.filename}
          </a>
        </p>
      )}
      <ActionForm
        key={file?.url ?? purpose}
        label={file ? t('Replace PDF') : t('Save PDF')}
        successMessage={t('PDF saved.')}
        onSuccess={reload}
        action={async (data) => {
          const pdf = chosenFile(data, 'proof');
          if (!pdf) throw new Error(t('Choose a PDF to upload.'));
          await apiFetch('/api/v1/market/files', {
            method: 'POST',
            csrfToken,
            body: { purpose, organizationId, ...(await pdfPayload(pdf)) },
          });
        }}
      >
        <FileField
          name="proof"
          label={file ? `Replace ${title}` : title}
          accept=".pdf,application/pdf"
          hint={`${description} PDF, up to 4 MB.`}
          required
        />
      </ActionForm>
    </div>
  );
}

function Application({
  id,
  csrfToken,
  refresh,
}: {
  id: string;
  csrfToken: string;
  refresh: () => Promise<void>;
}) {
  const t = useT();
  const application = useResource<OrganizationApplicationView>(`/api/v1/organizations/${id}`);
  const [editing, setEditing] = useState(false);
  const org = application.data;
  const documents = org?.verificationDocuments;
  if (application.needsMfa) {
    return (
      <div className={styles.welcomeForm}>
        <p className="notice">
          {t(
            'Your draft is saved. Verify your account to continue with your organization documents.',
          )}
        </p>
        <MfaSettings embedded returnTo="/welcome" onVerified={() => window.location.reload()} />
      </div>
    );
  }
  return (
    <div className={design.application}>
      <ResourceState {...application} retry={application.reload} />
      {org && documents && (
        <>
          {org.approvalStatus === 'REJECTED' && (
            <p className="notice">
              {t('NASJ requested changes:')}{' '}
              {org.approvalReason ?? t('Review your details and documents, then resubmit.')}
            </p>
          )}
          <section className={`panel ${styles.welcomeForm}`} aria-label={t('Organization details')}>
            <h2>{t('1. Organization details')}</h2>
            {org.registrationNumber && !editing ? (
              <>
                <p>
                  {org.name} · {org.registrationNumber}
                </p>
                <p>{t('Representative: {name}', { name: org.representativeName ?? '' })}</p>
                <Button type="button" variant="outline" onClick={() => setEditing(true)}>
                  {t('Edit details')}
                </Button>
              </>
            ) : (
              <ActionForm
                label={t('Save details')}
                onSuccess={async () => {
                  await application.reload();
                  setEditing(false);
                }}
                action={(data) =>
                  apiFetch(`/api/v1/organizations/${id}`, {
                    method: 'PATCH',
                    csrfToken,
                    body: applicationDetails(data),
                  })
                }
              >
                <ApplicationFields org={org} company={org.type === 'BUYER_BUSINESS'} />
              </ActionForm>
            )}
          </section>
          <section className={`panel ${styles.welcomeForm} ${styles.verificationDocuments}`}>
            <h2>{t('2. Verification documents')}</h2>
            <p>
              {t(
                'NASJ reviewers use these documents to check your application. Please leave out personal ID numbers and bank details.',
              )}
            </p>
            <ApplicationDocument
              organizationId={id}
              csrfToken={csrfToken}
              purpose="ORG_REGISTRATION"
              title={t('Organization registration')}
              description={t(
                'Provide a registration certificate or registry extract showing the legal name and registration reference.',
              )}
              file={documents.registration}
              reload={application.reload}
            />
            <ApplicationDocument
              organizationId={id}
              csrfToken={csrfToken}
              purpose="ORG_PROOF"
              title={t('Representative authority')}
              description={t(
                'Provide a signed mandate, appointment letter, or registry extract showing that you may act for the organization.',
              )}
              file={documents.authority}
              reload={application.reload}
            />
          </section>
          <section className={`panel ${styles.welcomeForm}`}>
            <h2>{t('3. Send for review')}</h2>
            {org.registrationNumber && documents.registration && documents.authority && !editing ? (
              <ActionForm
                label={
                  org.approvalStatus === 'REJECTED'
                    ? t('Resubmit application')
                    : t('Send application')
                }
                onSuccess={refresh}
                action={() =>
                  apiFetch(`/api/v1/market/organizations/${id}/submit`, {
                    method: 'POST',
                    csrfToken,
                  })
                }
              />
            ) : (
              <p>{t('Save the registration number and both PDFs to submit.')}</p>
            )}
          </section>
        </>
      )}
    </div>
  );
}

export function Welcome({ csrfToken }: { csrfToken: string }) {
  const t = useT();
  const router = useRouter();
  const context = useResource<IdentityContext>('/api/v1/me/context');
  const [choice, setChoice] = useState<ApplicantType | null>(null);
  const trigger = useRef<HTMLButtonElement | null>(null);
  const others = context.data?.organizations.filter((org) => org.type !== 'INTERNAL') ?? [];
  const own = others.find((org) => org.approvalStatus !== 'REJECTED') ?? others[0];
  return (
    <div className={design.page}>
      <ResourceState {...context} retry={context.reload} />
      {context.data && !own && (
        <>
          <div className={design.hero}>
            <Image
              className={design.mascot}
              src={nasoujArt.poses.wave}
              alt={t('Nasouj, the NASJ assistant, waving')}
              width={250}
              height={335}
              preload
            />
            <h1>{t('Welcome to NASJ')}</h1>
            <p>
              {t(
                'A digital platform that connects Tunisian women artisans, their creations, and new opportunities.',
              )}
            </p>
            <div className={design.benefits}>
              <div>
                <UsersRound aria-hidden="true" />
                <div>
                  <strong>{t('Connect')}</strong>
                  <span>{t('with artisans')}</span>
                </div>
              </div>
              <div>
                <ShoppingBag aria-hidden="true" />
                <div>
                  <strong>{t('Showcase')}</strong>
                  <span>{t('your craftsmanship')}</span>
                </div>
              </div>
              <div>
                <ChartNoAxesCombined aria-hidden="true" />
                <div>
                  <strong>{t('Grow')}</strong>
                  <span>{t('your impact')}</span>
                </div>
              </div>
            </div>
          </div>
          <h2 className="sr-only">{t('Who are you joining us as?')}</h2>
          <div className={design.choices}>
            <button
              className={design.choice}
              type="button"
              onClick={(event) => {
                trigger.current = event.currentTarget;
                setChoice('BUYER_BUSINESS');
              }}
            >
              <span className={design.choicePhoto}>
                <Image
                  src="/brand/artisan-weaving.jpg"
                  alt=""
                  fill
                  sizes="(max-width: 650px) 45vw, 420px"
                />
              </span>
              <span className={design.choiceIcon}>
                <Building2 aria-hidden="true" />
              </span>
              <strong>{t('Create a company')}</strong>
              <span>{t('Order handmade gifts and products')}</span>
              <span className={design.cta}>
                {t('I’m a Company')}
                <ArrowRight className="flip-rtl" aria-hidden="true" />
              </span>
            </button>
            <button
              className={design.choice}
              type="button"
              onClick={(event) => {
                trigger.current = event.currentTarget;
                setChoice('ASSOCIATION');
              }}
            >
              <span className={design.choicePhoto}>
                <Image
                  src="/landing/embroidery.jpg"
                  alt=""
                  fill
                  sizes="(max-width: 650px) 45vw, 420px"
                />
              </span>
              <span className={design.choiceIcon}>
                <HandHeart aria-hidden="true" />
              </span>
              <strong>{t('Create an association')}</strong>
              <span>{t('Support and promote the work of women artisans.')}</span>
              <span className={design.cta}>
                {t('I’m an Association')}
                <ArrowRight className="flip-rtl" aria-hidden="true" />
              </span>
            </button>
          </div>
          <p className={design.footnote}>
            <Info size={22} aria-hidden="true" />
            {t('Choose the organization you represent to get started.')}
          </p>
        </>
      )}
      {own && (own.approvalStatus === 'DRAFT' || own.approvalStatus === 'REJECTED') && (
        <>
          <h1 className="onboarding-heading" tabIndex={-1}>
            {own.approvalStatus === 'DRAFT'
              ? t('Finish your application')
              : t('Update your application')}
          </h1>
          <Application key={own.id} id={own.id} csrfToken={csrfToken} refresh={context.reload} />
        </>
      )}
      {own?.approvalStatus === 'PENDING_REVIEW' && (
        <section className={design.status}>
          <Clock3 aria-hidden="true" />
          <h1>{t('Your application is in review')}</h1>
          <p>
            {t(
              'NASJ is reviewing {name}. Check back here for the decision or any requested changes.',
              {
                name: own.name,
              },
            )}
          </p>
        </section>
      )}
      {own?.approvalStatus === 'APPROVED' && (
        <section className={design.status}>
          <CircleCheck aria-hidden="true" />
          <h1>{t('{name} is approved', { name: own.name })}</h1>
          <Link href={context.data?.landingPath ?? '/dashboard'}>{t('Open your workspace')}</Link>
        </section>
      )}
      {own?.approvalStatus === 'SUSPENDED' && (
        <section className={design.status}>
          <CircleAlert aria-hidden="true" />
          <h1>{t('{name} is suspended', { name: own.name })}</h1>
          <p>{t('Please contact the NASJ team.')}</p>
        </section>
      )}
      <Modal
        className={design.dialog}
        onCloseAutoFocus={(event) => {
          event.preventDefault();
          if (trigger.current?.isConnected) trigger.current.focus();
          else document.querySelector<HTMLElement>('.onboarding-heading')?.focus();
        }}
        headingIcon={
          <span className={design.headingIcon}>
            {choice === 'ASSOCIATION' ? (
              <HandHeart aria-hidden="true" />
            ) : (
              <Building2 aria-hidden="true" />
            )}
          </span>
        }
        progress={
          <div className={design.progress}>
            <span>{t('Step 2 of 3')}</span>
            <OnboardingStepper step={2} compact />
          </div>
        }
        sidePanel={
          <aside className={design.sidePanel} aria-hidden="true">
            <div className={design.sidePhoto}>
              <Image
                src={
                  choice === 'ASSOCIATION'
                    ? '/landing/embroidery.jpg'
                    : '/brand/artisan-weaving.jpg'
                }
                alt=""
                fill
                sizes="260px"
              />
            </div>
            <Image
              className={design.sideMark}
              src="/brand/nasj-mark.png"
              alt=""
              width={160}
              height={160}
            />
            <Weave />
          </aside>
        }
        open={choice !== null}
        onOpenChange={(open) => !open && setChoice(null)}
        title={
          choice === 'ASSOCIATION' ? t('Register your association') : t('Register your company')
        }
        description={t(
          'Save your organization details first. Add your verification documents when the draft is ready.',
        )}
      >
        <p className={design.draftNotice}>
          <Save size={22} aria-hidden="true" />
          {t('Your details are saved as a draft when you choose Save and continue.')}
        </p>
        <ActionForm
          secondaryAction={
            <Button type="button" variant="outline" onClick={() => setChoice(null)}>
              {t('Cancel')}
            </Button>
          }
          label={t('Save and continue')}
          successMessage={t('Application draft saved.')}
          onSuccess={async () => {
            setChoice(null);
            await context.reload();
            router.refresh();
          }}
          action={async (data) => {
            const details = applicationDetails(data);
            try {
              await apiFetch('/api/v1/organizations', {
                method: 'POST',
                csrfToken,
                body: { ...details, type: choice, country: 'TN' },
              });
            } catch (error) {
              // A connection can drop after the server has saved the draft. Check before offering a retry.
              if (!(error instanceof ApiError) || error.status < 500) throw error;
              const current = await apiFetch<IdentityContext>('/api/v1/me/context').catch(
                () => null,
              );
              if (
                current?.organizations.some(
                  (org) =>
                    org.type === choice &&
                    org.name === details.name &&
                    org.approvalStatus !== 'REJECTED',
                )
              )
                return;
              throw new Error(
                t(
                  'We couldn’t confirm that your draft was saved. Your details are still here. Choose Save and continue to retry.',
                ),
              );
            }
          }}
        >
          <ApplicationFields company={choice === 'BUYER_BUSINESS'} />
        </ActionForm>
      </Modal>
      <Weave className={design.border} />
    </div>
  );
}
