import { All, Controller, Inject, Req, Res } from '@nestjs/common';
import type { Request, Response } from 'express';
import { Public } from '../../common/identity.js';
import { AssistantMcpService } from './assistant-mcp.service.js';

// Internal MCP endpoint for the Nasouj worker. Outside /api, so neither nginx nor the
// Next.js rewrite forwards it from the internet. Public only to the session guard: every
// request must carry a valid tool token, checked in AssistantMcpService.authorize.
@Controller('internal/mcp')
export class AssistantMcpController {
  constructor(@Inject(AssistantMcpService) private readonly mcp: AssistantMcpService) {}
  // nosemgrep: nasj-public-route -- internal route authorizes each request with a signed tool token.
  @Public()
  @All()
  handle(@Req() req: Request, @Res() res: Response) {
    return this.mcp.handle(req, res);
  }
}
