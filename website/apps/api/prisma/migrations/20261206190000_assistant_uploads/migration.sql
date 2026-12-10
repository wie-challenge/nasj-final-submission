-- Short-lived files attached to Nasouj chats (photos and PDFs). Additive; rows expire after
-- 24 hours and are deleted by the assistant upload service. Size and type are enforced here too.
CREATE TABLE "AssistantUpload" (
    "id" TEXT NOT NULL,
    "userId" TEXT NOT NULL,
    "filename" TEXT NOT NULL CHECK (char_length("filename") BETWEEN 1 AND 120),
    "mime" TEXT NOT NULL CHECK ("mime" IN ('image/png', 'image/jpeg', 'image/webp', 'application/pdf')),
    "bytes" BYTEA NOT NULL CHECK (octet_length("bytes") BETWEEN 1 AND 4194304),
    "sha256" TEXT NOT NULL CHECK ("sha256" ~ '^[0-9a-f]{64}$'),
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "expiresAt" TIMESTAMP(3) NOT NULL,
    CONSTRAINT "AssistantUpload_pkey" PRIMARY KEY ("id"),
    CONSTRAINT "AssistantUpload_expiry_check" CHECK ("expiresAt" > "createdAt" AND "expiresAt" <= "createdAt" + INTERVAL '24 hours')
);

CREATE INDEX "AssistantUpload_userId_createdAt_idx" ON "AssistantUpload"("userId", "createdAt");
CREATE INDEX "AssistantUpload_expiresAt_idx" ON "AssistantUpload"("expiresAt");

ALTER TABLE "AssistantUpload" ADD CONSTRAINT "AssistantUpload_userId_fkey" FOREIGN KEY ("userId") REFERENCES "User"("id") ON DELETE CASCADE ON UPDATE CASCADE;
