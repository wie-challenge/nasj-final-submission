-- CreateEnum
CREATE TYPE "WellnessDeviceStatus" AS ENUM ('PAIRING', 'ACTIVE', 'REVOKED', 'UNPAIRED', 'LOST');

-- CreateEnum
CREATE TYPE "WellnessDeviceSource" AS ENUM ('SIMULATOR', 'PHYSICAL');

-- CreateEnum
CREATE TYPE "WellnessEventStatus" AS ENUM ('ACCEPTED', 'QUARANTINED', 'PROCESSED', 'SUPPRESSED');

-- CreateEnum
CREATE TYPE "WellnessPrivacyRequestType" AS ENUM ('EXPORT', 'DELETE');

-- CreateEnum
CREATE TYPE "WellnessPrivacyRequestStatus" AS ENUM ('PENDING', 'COMPLETE', 'FAILED');

-- Retention periods remain unset and proposed until governance approves a policy.
CREATE TYPE "WellnessRetentionScope" AS ENUM ('RAW_EVENTS', 'QUARANTINE', 'SUMMARIES');
CREATE TYPE "WellnessRetentionStatus" AS ENUM ('PROPOSED', 'APPROVED', 'RETIRED');

-- CreateTable
CREATE TABLE "WellnessDevice" (
    "id" TEXT NOT NULL,
    "wearerRef" TEXT NOT NULL,
    "label" TEXT NOT NULL DEFAULT 'NASJ wearable',
    "status" "WellnessDeviceStatus" NOT NULL DEFAULT 'PAIRING',
    "source" "WellnessDeviceSource" NOT NULL DEFAULT 'SIMULATOR',
    "credentialVerifier" TEXT,
    "credentialSalt" TEXT,
    "credentialVersion" INTEGER NOT NULL DEFAULT 0,
    "lastSequence" INTEGER NOT NULL DEFAULT 0,
    "pairedAt" TIMESTAMP(3),
    "lastSeenAt" TIMESTAMP(3),
    "revokedAt" TIMESTAMP(3),
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "WellnessDevice_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "WellnessPairingChallenge" (
    "id" TEXT NOT NULL,
    "wearerRef" TEXT NOT NULL,
    "deviceId" TEXT,
    "tokenHash" TEXT NOT NULL,
    "expiresAt" TIMESTAMP(3) NOT NULL,
    "usedAt" TIMESTAMP(3),
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "WellnessPairingChallenge_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "WellnessConsent" (
    "wearerRef" TEXT NOT NULL,
    "collectionEnabled" BOOLEAN NOT NULL DEFAULT false,
    "syncEnabled" BOOLEAN NOT NULL DEFAULT false,
    "researchOptIn" BOOLEAN NOT NULL DEFAULT false,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "WellnessConsent_pkey" PRIMARY KEY ("wearerRef")
);

-- CreateTable
CREATE TABLE "WellnessConsentHistory" (
    "id" TEXT NOT NULL,
    "wearerRef" TEXT NOT NULL,
    "consent" JSONB NOT NULL,
    "recordedAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "WellnessConsentHistory_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "WellnessEventRecord" (
    "id" TEXT NOT NULL,
    "wearerRef" TEXT NOT NULL,
    "deviceId" TEXT NOT NULL,
    "eventId" TEXT NOT NULL,
    "deviceSeq" INTEGER NOT NULL,
    "digest" TEXT NOT NULL,
    "payload" JSONB NOT NULL,
    "status" "WellnessEventStatus" NOT NULL DEFAULT 'ACCEPTED',
    "receivedAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "processedAt" TIMESTAMP(3),

    CONSTRAINT "WellnessEventRecord_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "WellnessEventQuarantine" (
    "id" TEXT NOT NULL,
    "wearerRef" TEXT NOT NULL,
    "deviceId" TEXT NOT NULL,
    "eventId" TEXT NOT NULL,
    "deviceSeq" INTEGER NOT NULL,
    "digest" TEXT NOT NULL,
    "payload" JSONB NOT NULL,
    "reason" TEXT NOT NULL,
    "receivedAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "WellnessEventQuarantine_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "WellnessSummary" (
    "id" TEXT NOT NULL,
    "wearerRef" TEXT NOT NULL,
    "summaryDate" TEXT NOT NULL,
    "timezone" TEXT NOT NULL,
    "definitionVersion" INTEGER NOT NULL,
    "payload" JSONB NOT NULL,
    "sourceUpdatedAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "WellnessSummary_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "WellnessPrivacyRequest" (
    "id" TEXT NOT NULL,
    "wearerRef" TEXT NOT NULL,
    "type" "WellnessPrivacyRequestType" NOT NULL,
    "status" "WellnessPrivacyRequestStatus" NOT NULL DEFAULT 'PENDING',
    "requestedAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "completedAt" TIMESTAMP(3),
    "result" JSONB,

    CONSTRAINT "WellnessPrivacyRequest_pkey" PRIMARY KEY ("id")
);

CREATE TABLE "WellnessRetentionPolicy" (
    "id" TEXT NOT NULL,
    "scope" "WellnessRetentionScope" NOT NULL,
    "version" INTEGER NOT NULL,
    "retentionDays" INTEGER,
    "status" "WellnessRetentionStatus" NOT NULL DEFAULT 'PROPOSED',
    "rationale" TEXT NOT NULL,
    "approvedAt" TIMESTAMP(3),
    "effectiveAt" TIMESTAMP(3),
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "WellnessRetentionPolicy_pkey" PRIMARY KEY ("id"),
    CONSTRAINT "WellnessRetentionPolicy_retentionDays_check" CHECK ("retentionDays" IS NULL OR "retentionDays" > 0),
    CONSTRAINT "WellnessRetentionPolicy_approval_check" CHECK ("status" <> 'APPROVED' OR ("retentionDays" IS NOT NULL AND "approvedAt" IS NOT NULL AND "effectiveAt" IS NOT NULL))
);

-- CreateIndex
CREATE INDEX "WellnessDevice_wearerRef_status_idx" ON "WellnessDevice"("wearerRef", "status");

-- CreateIndex
CREATE UNIQUE INDEX "WellnessPairingChallenge_tokenHash_key" ON "WellnessPairingChallenge"("tokenHash");

-- CreateIndex
CREATE INDEX "WellnessPairingChallenge_wearerRef_expiresAt_idx" ON "WellnessPairingChallenge"("wearerRef", "expiresAt");

-- CreateIndex
CREATE INDEX "WellnessConsentHistory_wearerRef_recordedAt_idx" ON "WellnessConsentHistory"("wearerRef", "recordedAt");

-- CreateIndex
CREATE INDEX "WellnessEventRecord_wearerRef_status_receivedAt_idx" ON "WellnessEventRecord"("wearerRef", "status", "receivedAt");

-- CreateIndex
CREATE INDEX "WellnessEventRecord_deviceId_receivedAt_idx" ON "WellnessEventRecord"("deviceId", "receivedAt");

-- CreateIndex
CREATE UNIQUE INDEX "WellnessEventRecord_deviceId_eventId_key" ON "WellnessEventRecord"("deviceId", "eventId");

-- CreateIndex
CREATE UNIQUE INDEX "WellnessEventRecord_deviceId_deviceSeq_key" ON "WellnessEventRecord"("deviceId", "deviceSeq");

-- CreateIndex
CREATE INDEX "WellnessEventQuarantine_wearerRef_receivedAt_idx" ON "WellnessEventQuarantine"("wearerRef", "receivedAt");

-- CreateIndex
CREATE INDEX "WellnessEventQuarantine_deviceId_eventId_idx" ON "WellnessEventQuarantine"("deviceId", "eventId");
CREATE UNIQUE INDEX "WellnessEventQuarantine_deviceId_eventId_digest_reason_key" ON "WellnessEventQuarantine"("deviceId", "eventId", "digest", "reason");

-- CreateIndex
CREATE INDEX "WellnessSummary_wearerRef_summaryDate_idx" ON "WellnessSummary"("wearerRef", "summaryDate");

-- CreateIndex
CREATE UNIQUE INDEX "WellnessSummary_wearerRef_summaryDate_timezone_definitionVe_key" ON "WellnessSummary"("wearerRef", "summaryDate", "timezone", "definitionVersion");

-- CreateIndex
CREATE INDEX "WellnessPrivacyRequest_wearerRef_status_requestedAt_idx" ON "WellnessPrivacyRequest"("wearerRef", "status", "requestedAt");

CREATE UNIQUE INDEX "WellnessRetentionPolicy_scope_version_key" ON "WellnessRetentionPolicy"("scope", "version");
CREATE INDEX "WellnessRetentionPolicy_scope_status_idx" ON "WellnessRetentionPolicy"("scope", "status");

INSERT INTO "WellnessRetentionPolicy" ("id", "scope", "version", "retentionDays", "status", "rationale", "updatedAt") VALUES
  ('wellness-retention-raw-v1', 'RAW_EVENTS', 1, NULL, 'PROPOSED', 'Retention duration requires data-governance approval.', CURRENT_TIMESTAMP),
  ('wellness-retention-quarantine-v1', 'QUARANTINE', 1, NULL, 'PROPOSED', 'Retention duration requires data-governance approval.', CURRENT_TIMESTAMP),
  ('wellness-retention-summaries-v1', 'SUMMARIES', 1, NULL, 'PROPOSED', 'Retention duration requires data-governance approval.', CURRENT_TIMESTAMP);

-- AddForeignKey
ALTER TABLE "WellnessSettings" ADD CONSTRAINT "WellnessSettings_wearerRef_fkey" FOREIGN KEY ("wearerRef") REFERENCES "User"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "WellnessDevice" ADD CONSTRAINT "WellnessDevice_wearerRef_fkey" FOREIGN KEY ("wearerRef") REFERENCES "User"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "WellnessPairingChallenge" ADD CONSTRAINT "WellnessPairingChallenge_wearerRef_fkey" FOREIGN KEY ("wearerRef") REFERENCES "User"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "WellnessPairingChallenge" ADD CONSTRAINT "WellnessPairingChallenge_deviceId_fkey" FOREIGN KEY ("deviceId") REFERENCES "WellnessDevice"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "WellnessConsent" ADD CONSTRAINT "WellnessConsent_wearerRef_fkey" FOREIGN KEY ("wearerRef") REFERENCES "User"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "WellnessConsentHistory" ADD CONSTRAINT "WellnessConsentHistory_wearerRef_fkey" FOREIGN KEY ("wearerRef") REFERENCES "User"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "WellnessEventRecord" ADD CONSTRAINT "WellnessEventRecord_wearerRef_fkey" FOREIGN KEY ("wearerRef") REFERENCES "User"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "WellnessEventRecord" ADD CONSTRAINT "WellnessEventRecord_deviceId_fkey" FOREIGN KEY ("deviceId") REFERENCES "WellnessDevice"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "WellnessEventQuarantine" ADD CONSTRAINT "WellnessEventQuarantine_wearerRef_fkey" FOREIGN KEY ("wearerRef") REFERENCES "User"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "WellnessEventQuarantine" ADD CONSTRAINT "WellnessEventQuarantine_deviceId_fkey" FOREIGN KEY ("deviceId") REFERENCES "WellnessDevice"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "WellnessSummary" ADD CONSTRAINT "WellnessSummary_wearerRef_fkey" FOREIGN KEY ("wearerRef") REFERENCES "User"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "WellnessPrivacyRequest" ADD CONSTRAINT "WellnessPrivacyRequest_wearerRef_fkey" FOREIGN KEY ("wearerRef") REFERENCES "User"("id") ON DELETE RESTRICT ON UPDATE CASCADE;
