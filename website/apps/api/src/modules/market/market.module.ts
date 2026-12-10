import { Module } from '@nestjs/common';
import { FoundationModule } from '../foundation/foundation.module.js';
import { OrganizationsModule } from '../organizations/organizations.module.js';
import { MailModule } from '../mail/mail.module.js';
import { MarketController } from './market.controller.js';
import { MarketService } from './market.service.js';
import { WellbeingController } from './wellbeing.controller.js';
import { WellbeingService } from './wellbeing.service.js';
@Module({
  imports: [FoundationModule, MailModule, OrganizationsModule],
  controllers: [MarketController, WellbeingController],
  providers: [MarketService, WellbeingService],
  exports: [MarketService],
})
export class MarketModule {}
