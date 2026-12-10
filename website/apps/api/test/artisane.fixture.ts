import { PrismaClient } from '@prisma/client';
import { PrismaPg } from '@prisma/adapter-pg';

// Loopback browser control only: makes one verified account a woman artisan with her own login,
// managed by an approved fictional association. Not registered in the application.
export async function seedBrowserArtisaneFixture(url: string, email: string) {
  const db = new PrismaClient({ adapter: new PrismaPg({ connectionString: url }) });
  try {
    const user = await db.user.findUniqueOrThrow({ where: { email } });
    const association = await db.organization.create({
      data: {
        name: 'Artisane browser association',
        slug: `artisane-browser-${user.id.toLowerCase()}`,
        type: 'ASSOCIATION',
        approvalStatus: 'APPROVED',
        region: 'Nabeul',
        description: 'Synthetic artisane browser fixture',
        contactEmail: 'artisane-association@example.com',
        representativeName: 'Synthetic coordinator',
        createdByUserId: user.id,
        members: {
          create: {
            userId: user.id,
            roles: { create: { role: 'ARTISAN', assignedByUserId: user.id } },
          },
        },
      },
    });
    const profile = await db.artisanProfile.create({
      data: { displayName: user.name, region: 'Nabeul', userId: user.id, equipment: [] },
    });
    await db.artisanManagement.create({
      data: {
        artisanProfileId: profile.id,
        organizationId: association.id,
        reason: 'Synthetic artisane browser fixture',
        recordedById: user.id,
      },
    });
  } finally {
    await db.$disconnect();
  }
}
