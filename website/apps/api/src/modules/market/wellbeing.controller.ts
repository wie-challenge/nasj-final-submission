import { Controller, Get, HttpCode, Inject, Param, Post } from '@nestjs/common';
import { resourceIdSchema } from '@nasj/contracts';
import { CurrentUser, type Actor } from '../../common/identity.js';
import { ZodValidationPipe } from '../../common/validation.pipe.js';
import { WellbeingService } from './wellbeing.service.js';

const rid = new ZodValidationPipe(resourceIdSchema);

// An artisane's wellbeing from her bracelet (see wellbeing.service.ts for who sees what).
@Controller('api/v1/wellbeing')
export class WellbeingController {
  constructor(@Inject(WellbeingService) private readonly wellbeing: WellbeingService) {}
  @Get('me') mine(@CurrentUser() a: Actor) {
    return this.wellbeing.mine(a);
  }
  @Get('association') association(@CurrentUser() a: Actor) {
    return this.wellbeing.association(a);
  }
  @Get('alerts') alerts(@CurrentUser() a: Actor) {
    return this.wellbeing.alerts(a);
  }
  @Post('alerts/:id/acknowledge') @HttpCode(200) acknowledge(
    @CurrentUser() a: Actor,
    @Param('id', rid) id: string,
  ) {
    return this.wellbeing.acknowledge(a, id);
  }
}
