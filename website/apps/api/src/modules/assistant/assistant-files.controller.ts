import { Controller, Get, Inject, Param, Post, Req, Res } from '@nestjs/common';
import type { Request, Response } from 'express';
import { Public } from '../../common/identity.js';
import { AssistantMcpService } from './assistant-mcp.service.js';

// Internal: the Nasouj worker downloads a file the user attached to this chat message.
// Outside /api like /internal/mcp, so it is never reachable from the internet. Public only to
// the session guard: the chat's tool token must list this file id (see AssistantMcpService).
@Controller('internal/files')
export class AssistantFilesController {
  constructor(@Inject(AssistantMcpService) private readonly mcp: AssistantMcpService) {}
  // nosemgrep: nasj-public-route -- internal route authorizes each request with a signed tool token.
  @Public()
  @Get(':id')
  read(@Param('id') id: string, @Req() req: Request, @Res() res: Response) {
    return this.mcp.download(req, res, id);
  }
}

// Internal: the worker saves a gift idea image it drew (draw_gift_idea) for this chat's user.
@Controller('internal/gift-ideas')
export class AssistantGiftIdeasController {
  constructor(@Inject(AssistantMcpService) private readonly mcp: AssistantMcpService) {}
  // nosemgrep: nasj-public-route -- internal route authorizes each request with a signed tool token.
  @Public()
  @Post()
  save(@Req() req: Request, @Res() res: Response) {
    return this.mcp.saveGiftIdea(req, res);
  }
}
