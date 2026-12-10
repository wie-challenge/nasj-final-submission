-- CreateTable
CREATE TABLE "WellnessSettings" (
    "wearerRef" TEXT NOT NULL,
    "timezone" TEXT NOT NULL DEFAULT 'Africa/Tunis',
    "reminderIntervalMs" INTEGER NOT NULL DEFAULT 2400000,
    "restResetMs" INTEGER NOT NULL DEFAULT 60000,
    "cooldownMs" INTEGER NOT NULL DEFAULT 300000,
    "syncedToPhysicalDevice" BOOLEAN NOT NULL DEFAULT false,
    "summaryAccessAllowed" BOOLEAN NOT NULL DEFAULT true,
    "collectionEnabled" BOOLEAN NOT NULL DEFAULT false,
    "syncEnabled" BOOLEAN NOT NULL DEFAULT false,
    "researchOptIn" BOOLEAN NOT NULL DEFAULT false,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "WellnessSettings_pkey" PRIMARY KEY ("wearerRef")
);

-- CreateTable
CREATE TABLE "AssistantActiveChat" (
    "userId" TEXT NOT NULL,
    "requestId" TEXT NOT NULL,
    "expiresAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "AssistantActiveChat_pkey" PRIMARY KEY ("userId")
);

-- CreateIndex
CREATE INDEX "AssistantActiveChat_expiresAt_idx" ON "AssistantActiveChat"("expiresAt");
