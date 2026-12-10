-- An artisane's own part of an order, and her bracelet's wellbeing. Additive only.

-- Her deadline (set by her association, before the company's date), her answer, and when she
-- finished.
ALTER TABLE "MarketOrderArtisan" ADD COLUMN "dueAt" TIMESTAMP(3);
ALTER TABLE "MarketOrderArtisan" ADD COLUMN "acceptedAt" TIMESTAMP(3);
ALTER TABLE "MarketOrderArtisan" ADD COLUMN "declinedAt" TIMESTAMP(3);
ALTER TABLE "MarketOrderArtisan" ADD COLUMN "declineReason" TEXT;
ALTER TABLE "MarketOrderArtisan" ADD COLUMN "finishedAt" TIMESTAMP(3);
ALTER TABLE "MarketOrderArtisan" ADD CONSTRAINT "MarketOrderArtisan_one_answer_check"
    CHECK ("acceptedAt" IS NULL OR "declinedAt" IS NULL);
ALTER TABLE "MarketOrderArtisan" ADD CONSTRAINT "MarketOrderArtisan_finished_after_accept_check"
    CHECK ("finishedAt" IS NULL OR "acceptedAt" IS NOT NULL);

-- Bracelet readings. The association only ever sees the state derived from them.
CREATE TABLE "ArtisaneVitals" (
    "id" TEXT NOT NULL,
    "artisanProfileId" TEXT NOT NULL,
    "recordedAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "heartRate" INTEGER NOT NULL,
    "systolic" INTEGER NOT NULL,
    "diastolic" INTEGER NOT NULL,
    "oxygen" INTEGER NOT NULL,
    "temperatureTenths" INTEGER NOT NULL,
    "state" TEXT NOT NULL,
    "scenario" TEXT NOT NULL DEFAULT 'FINE',
    "latitude" DOUBLE PRECISION NOT NULL,
    "longitude" DOUBLE PRECISION NOT NULL,
    "source" TEXT NOT NULL DEFAULT 'SIMULATED',
    CONSTRAINT "ArtisaneVitals_pkey" PRIMARY KEY ("id"),
    CONSTRAINT "ArtisaneVitals_state_check" CHECK ("state" IN ('FINE', 'NOT_OK', 'DANGER')),
    CONSTRAINT "ArtisaneVitals_scenario_check" CHECK ("scenario" IN ('FINE', 'NOT_OK', 'DANGER'))
);
CREATE INDEX "ArtisaneVitals_artisanProfileId_recordedAt_idx" ON "ArtisaneVitals"("artisanProfileId", "recordedAt");
ALTER TABLE "ArtisaneVitals" ADD CONSTRAINT "ArtisaneVitals_artisanProfileId_fkey" FOREIGN KEY ("artisanProfileId") REFERENCES "ArtisanProfile"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- Danger alerts for her association.
CREATE TABLE "ArtisaneWellbeingAlert" (
    "id" TEXT NOT NULL,
    "artisanProfileId" TEXT NOT NULL,
    "organizationId" TEXT NOT NULL,
    "openedAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "latitude" DOUBLE PRECISION NOT NULL,
    "longitude" DOUBLE PRECISION NOT NULL,
    "acknowledgedAt" TIMESTAMP(3),
    "acknowledgedById" TEXT,
    "closedAt" TIMESTAMP(3),
    CONSTRAINT "ArtisaneWellbeingAlert_pkey" PRIMARY KEY ("id")
);
CREATE INDEX "ArtisaneWellbeingAlert_organizationId_closedAt_idx" ON "ArtisaneWellbeingAlert"("organizationId", "closedAt");
CREATE INDEX "ArtisaneWellbeingAlert_artisanProfileId_closedAt_idx" ON "ArtisaneWellbeingAlert"("artisanProfileId", "closedAt");
ALTER TABLE "ArtisaneWellbeingAlert" ADD CONSTRAINT "ArtisaneWellbeingAlert_artisanProfileId_fkey" FOREIGN KEY ("artisanProfileId") REFERENCES "ArtisanProfile"("id") ON DELETE CASCADE ON UPDATE CASCADE;
-- At most one open alert per artisane.
CREATE UNIQUE INDEX "ArtisaneWellbeingAlert_one_open_idx" ON "ArtisaneWellbeingAlert"("artisanProfileId") WHERE "closedAt" IS NULL;
