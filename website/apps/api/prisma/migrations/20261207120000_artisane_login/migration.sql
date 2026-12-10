-- A woman's own login: her association invites her email, and the invitation names her artisane
-- profile. Additive; such an invitation can only grant the ARTISAN role.
ALTER TABLE "Invitation" ADD COLUMN "artisanProfileId" TEXT;
ALTER TABLE "Invitation" ADD CONSTRAINT "Invitation_artisan_role_check"
    CHECK ("artisanProfileId" IS NULL OR "roles" = ARRAY['ARTISAN']::"BusinessRole"[]);

CREATE INDEX "Invitation_artisanProfileId_status_idx" ON "Invitation"("artisanProfileId", "status");

ALTER TABLE "Invitation" ADD CONSTRAINT "Invitation_artisanProfileId_fkey" FOREIGN KEY ("artisanProfileId") REFERENCES "ArtisanProfile"("id") ON DELETE RESTRICT ON UPDATE CASCADE;
