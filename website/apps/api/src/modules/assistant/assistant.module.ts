import { Module } from '@nestjs/common';
import { FoundationModule } from '../foundation/foundation.module.js';
import { MarketModule } from '../market/market.module.js';
import { AssistantMcpController } from './assistant-mcp.controller.js';
import { AssistantMcpService } from './assistant-mcp.service.js';
import { AssistantSpeechService } from './assistant-speech.service.js';
import { AssistantUploadService } from './assistant-upload.service.js';
import { AssistantVoiceService } from './assistant-voice.service.js';
import {
  AssistantFilesController,
  AssistantGiftIdeasController,
} from './assistant-files.controller.js';
import { AssistantController } from './assistant.controller.js';
import { AssistantService } from './assistant.service.js';

@Module({
  imports: [FoundationModule, MarketModule],
  controllers: [
    AssistantController,
    AssistantMcpController,
    AssistantFilesController,
    AssistantGiftIdeasController,
  ],
  providers: [
    AssistantService,
    AssistantMcpService,
    AssistantUploadService,
    AssistantVoiceService,
    AssistantSpeechService,
  ],
})
export class AssistantModule {}
