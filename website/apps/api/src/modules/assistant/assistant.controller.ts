import { Body, Controller, Get, HttpCode, Inject, Param, Post, Res } from '@nestjs/common';
import {
  assistantChatSchema,
  assistantSpeakSchema,
  assistantTranscribeSchema,
  assistantUploadSchema,
  type AssistantChat,
  type AssistantSpeakInput,
  type AssistantTranscribeInput,
  type AssistantUploadInput,
} from '@nasj/contracts';
import type { Response } from 'express';
import { CurrentUser, type Actor } from '../../common/identity.js';
import { ZodValidationPipe } from '../../common/validation.pipe.js';
import { AssistantSpeechService } from './assistant-speech.service.js';
import { AssistantUploadService } from './assistant-upload.service.js';
import { AssistantVoiceService } from './assistant-voice.service.js';
import { AssistantService } from './assistant.service.js';

@Controller('api/v1/assistant')
export class AssistantController {
  constructor(
    @Inject(AssistantService) private readonly assistant: AssistantService,
    @Inject(AssistantUploadService) private readonly uploads: AssistantUploadService,
    @Inject(AssistantVoiceService) private readonly voice: AssistantVoiceService,
    @Inject(AssistantSpeechService) private readonly speech: AssistantSpeechService,
  ) {}
  @Get('status')
  status() {
    return this.assistant.status();
  }
  @Post('chat')
  chat(
    @CurrentUser() actor: Actor,
    @Body(new ZodValidationPipe(assistantChatSchema)) input: AssistantChat,
    @Res() response: Response,
  ) {
    return this.assistant.stream(actor, input, response);
  }
  @Post('uploads')
  upload(
    @CurrentUser() actor: Actor,
    @Body(new ZodValidationPipe(assistantUploadSchema)) input: AssistantUploadInput,
  ) {
    return this.uploads.upload(actor, input);
  }
  // The user's own images only (gift ideas Nasouj drew, photos they attached); 24 hours.
  @Get('uploads/:id')
  async image(@CurrentUser() actor: Actor, @Param('id') id: string, @Res() res: Response) {
    const file = await this.uploads.ownImage(actor, id);
    res
      .status(200)
      .set({
        'Content-Type': file.mime,
        'Cache-Control': 'private, no-store',
        'X-Content-Type-Options': 'nosniff',
        'Content-Disposition': 'inline',
      })
      .send(Buffer.from(file.bytes));
  }
  @Post('transcribe')
  @HttpCode(200)
  transcribe(
    @CurrentUser() actor: Actor,
    @Body(new ZodValidationPipe(assistantTranscribeSchema)) input: AssistantTranscribeInput,
  ) {
    return this.voice.transcribe(actor, input);
  }
  // One of Nasouj's answers read aloud; the MP3 comes back as base64 and is not stored.
  @Post('speak')
  @HttpCode(200)
  speak(
    @CurrentUser() actor: Actor,
    @Body(new ZodValidationPipe(assistantSpeakSchema)) input: AssistantSpeakInput,
  ) {
    return this.speech.speak(actor, input);
  }
}
