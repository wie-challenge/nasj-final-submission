'use client';
import { type ChangeEvent, type FormEvent, useEffect, useRef, useState } from 'react';
import Image from 'next/image';
import Link from 'next/link';
import {
  FileText,
  LoaderCircle,
  Maximize2,
  MessageSquare,
  Mic,
  Minimize2,
  Paperclip,
  Plus,
  Send,
  Square,
  Trash2,
  Volume2,
  X,
} from 'lucide-react';
import {
  nasoujCopy,
  nasoujReply,
  nasoujSuggestions,
  type NasoujLocale,
  type NasoujRole,
} from './nasouj-demo-replies';
import {
  assistantUploadMimes,
  type AssistantAction,
  type AssistantChat,
  type AssistantUploadView,
  type MeView,
} from '@nasj/contracts';
import { useI18n } from '@/i18n/client';
import { apiFetch } from '@/lib/api';
import {
  deleteConversation,
  keepConversations,
  loadConversations,
  saveConversation,
  setKeepConversations,
  titleOf,
  type Conversation,
} from '@/lib/nasouj-history';
import {
  streamAssistant,
  uploadAssistantFile,
  type AssistantActivity,
  type UploadProblem,
} from '@/lib/assistant-stream';
import {
  startRecording,
  transcribeVoice,
  voiceSupported,
  type VoiceProblem,
} from '@/lib/voice-recorder';
import { isLatinDerja, speakAnswer, speechSupported, type SpeakProblem } from '@/lib/nasouj-speech';
import { NasoujActionCard } from './nasouj-action-card';
import { nasoujArt } from './nasouj-assets';
import { NasoujText } from './nasouj-text';

type Message = {
  id: number;
  from: 'user' | 'nasouj';
  text: string;
  complete?: boolean;
  guide?: boolean;
  file?: string;
  image?: string; // a gift idea Nasouj drew: one of the user's uploads (24 hours)
  actions?: AssistantAction[]; // agent mode proposals, each confirmed by the user
};

// Speech language: detected by default. A choice only helps when detection gets it wrong
// (English or French); Arabic is never forced, because forcing it made Derja worse.
type VoiceLanguage = 'auto' | NasoujLocale;
const VOICE_KEY = 'nasouj:voice-language';
const voiceLanguages: { id: VoiceLanguage; name: Record<NasoujLocale, string> }[] = [
  { id: 'auto', name: { en: 'Automatic', fr: 'Automatique', ar: 'أوتوماتيك' } },
  { id: 'en', name: { en: 'English', fr: 'Anglais', ar: 'نقليزية' } },
  { id: 'fr', name: { en: 'French', fr: 'Français', ar: 'فرنسية' } },
  {
    id: 'ar',
    name: { en: 'Arabic or Tunisian', fr: 'Arabe ou tunisien', ar: 'عربي ولا تونسي' },
  },
];
const supportLabel: Record<NasoujLocale, string> = {
  en: 'Talk to a person',
  fr: 'Parler à une personne',
  ar: 'احكي مع شخص',
};
const errorCopy: Record<NasoujLocale, string> = {
  en: 'Nasouj could not complete this reply. Please try again or contact support.',
  fr: 'Nasouj ne peut pas terminer cette réponse. Réessayez ou contactez le support.',
  ar: 'نسوج ما نجمش يكمّل الجواب. عاود جرّب ولا احكي مع الدعم.',
};
// Short label in the typing bubble while Nasouj reads the user's own data or file.
const toolCopy: Record<NasoujLocale, Record<AssistantActivity, string>> = {
  en: {
    search_products: 'Searching the catalog…',
    get_my_cart: 'Checking your cart…',
    list_my_orders: 'Checking your orders…',
    get_order: 'Checking this order…',
    list_my_notifications: 'Checking your notifications…',
    draw_gift_idea: 'Drawing a gift idea…',
    propose_cart_quantity: 'Preparing a proposal…',
    propose_cancel_order: 'Preparing a proposal…',
    propose_custom_request: 'Preparing a proposal…',
    propose_checkout: 'Preparing your order…',
    propose_order_step: 'Preparing a proposal…',
    propose_open_page: 'Preparing a link…',
    get_my_work: 'Checking what is waiting for you…',
    list_my_products: 'Checking your products…',
    get_artisanes_summary: 'Checking your artisanes…',
    list_payments_to_check: 'Checking payments…',
    list_products_to_review: 'Checking products to review…',
    list_organizations_to_review: 'Checking organizations to review…',
    get_my_artisane_work: 'Looking at your work…',
    propose_my_work_step: 'Preparing a card for you…',
    propose_help_request: 'Preparing your request…',
    reading: 'Reading your file…',
  },
  fr: {
    search_products: 'Recherche dans le catalogue…',
    get_my_cart: 'Lecture de votre panier…',
    list_my_orders: 'Lecture de vos commandes…',
    get_order: 'Lecture de cette commande…',
    list_my_notifications: 'Lecture de vos notifications…',
    draw_gift_idea: 'Dessin d’une idée de cadeau…',
    propose_cart_quantity: 'Préparation d’une proposition…',
    propose_cancel_order: 'Préparation d’une proposition…',
    propose_custom_request: 'Préparation d’une proposition…',
    propose_checkout: 'Préparation de votre commande…',
    propose_order_step: 'Préparation d’une proposition…',
    propose_open_page: 'Préparation d’un lien…',
    get_my_work: 'Vérification de ce qui vous attend…',
    list_my_products: 'Lecture de vos produits…',
    get_artisanes_summary: 'Lecture de vos artisanes…',
    list_payments_to_check: 'Lecture des paiements…',
    list_products_to_review: 'Lecture des produits à valider…',
    list_organizations_to_review: 'Lecture des organisations à valider…',
    get_my_artisane_work: 'Lecture de votre travail…',
    propose_my_work_step: 'Préparation d’une carte pour vous…',
    propose_help_request: 'Préparation de votre demande…',
    reading: 'Lecture de votre fichier…',
  },
  ar: {
    search_products: 'قاعد نلوّج في الكتالوج…',
    get_my_cart: 'قاعد نشوف في السلة متاعك…',
    list_my_orders: 'قاعد نشوف في الطلبيات متاعك…',
    get_order: 'قاعد نشوف في الطلبية هاذي…',
    list_my_notifications: 'قاعد نشوف في الإشعارات متاعك…',
    draw_gift_idea: 'قاعد نرسم فكرة هدية…',
    propose_cart_quantity: 'قاعد نحضّر اقتراح…',
    propose_cancel_order: 'قاعد نحضّر اقتراح…',
    propose_custom_request: 'قاعد نحضّر اقتراح…',
    propose_checkout: 'قاعد نحضّر الطلبية متاعك…',
    propose_order_step: 'قاعد نحضّر اقتراح…',
    propose_open_page: 'قاعد نحضّر الرابط…',
    get_my_work: 'قاعد نشوف شنوّة يستنى فيك…',
    list_my_products: 'قاعد نشوف في المنتوجات متاعك…',
    get_artisanes_summary: 'قاعد نشوف في الحرفيات متاعك…',
    list_payments_to_check: 'قاعد نشوف في الخلاصات…',
    list_products_to_review: 'قاعد نشوف في المنتوجات اللي تستنى المراجعة…',
    list_organizations_to_review: 'قاعد نشوف في المنظمات اللي تستنى المراجعة…',
    get_my_artisane_work: 'قاعد نشوف في الخدمة متاعك…',
    propose_my_work_step: 'قاعد نحضّرلك في كارت…',
    propose_help_request: 'قاعد نحضّر في الطلب متاعك…',
    reading: 'قاعد نقرا في الفيشي متاعك…',
  },
};
// Shown under every image Nasouj draws: it is an idea, never a product photo or a promise.
const ideaCopy = {
  en: {
    label: 'AI concept image, not a product photo',
    use: 'Use it for a custom request',
  },
  fr: {
    label: 'Image conceptuelle générée par IA, pas une photo de produit',
    use: 'L’utiliser pour une demande sur mesure',
  },
  ar: {
    label: 'تصويرة فكرة بالذكاء الاصطناعي، موش تصويرة منتوج',
    use: 'استعملها في طلب خاص',
  },
} satisfies Record<NasoujLocale, Record<string, string>>;
const fileCopy = {
  en: {
    attach: 'Attach a photo or PDF',
    remove: 'Remove file',
    uploading: 'Uploading…',
    ask: 'What is in this file?',
    problems: {
      FILE_TOO_LARGE: 'Choose a file no larger than 4 MB.',
      FILE_TYPE_REJECTED: 'Attach a PNG, JPEG or WebP photo, or a PDF.',
      UPLOAD_FAILED: 'This file could not be sent. Please try again.',
    },
  },
  fr: {
    attach: 'Joindre une photo ou un PDF',
    remove: 'Retirer le fichier',
    uploading: 'Envoi…',
    ask: 'Que contient ce fichier ?',
    problems: {
      FILE_TOO_LARGE: 'Choisissez un fichier de 4 Mo maximum.',
      FILE_TYPE_REJECTED: 'Joignez une photo PNG, JPEG ou WebP, ou un PDF.',
      UPLOAD_FAILED: "Ce fichier n'a pas pu être envoyé. Réessayez.",
    },
  },
  ar: {
    attach: 'زيد تصويرة ولا PDF',
    remove: 'نحّي الفيشي',
    uploading: 'قاعد يتبعث…',
    ask: 'شنوّة فما في الفيشي هذا؟',
    problems: {
      FILE_TOO_LARGE: 'اختار فيشي ما يفوتش 4 ميغا.',
      FILE_TYPE_REJECTED: 'زيد تصويرة PNG ولا JPEG ولا WebP، ولا PDF.',
      UPLOAD_FAILED: 'الفيشي ما تبعثش. عاود جرّب.',
    },
  },
} satisfies Record<
  NasoujLocale,
  { problems: Record<UploadProblem, string> } & Record<string, unknown>
>;
const MAX_RECORDING_SECONDS = 30;
const voiceCopy = {
  en: {
    start: 'Speak your question',
    stop: 'Stop recording',
    recording: 'Listening…',
    working: 'Writing what you said…',
    problems: {
      MIC_BLOCKED: 'The microphone is blocked. Allow it in your browser, or type instead.',
      NOT_HEARD: 'Nasouj could not hear that. Try again closer to the microphone, or type.',
      VOICE_UNAVAILABLE: 'Voice input is not available right now. Please type your question.',
      VOICE_LIMIT: 'Too many recordings for now. Please type your question.',
    },
  },
  fr: {
    start: 'Dicter votre question',
    stop: "Arrêter l'enregistrement",
    recording: 'Écoute…',
    working: 'Transcription…',
    problems: {
      MIC_BLOCKED: 'Le micro est bloqué. Autorisez-le dans le navigateur, ou écrivez.',
      NOT_HEARD: "Nasouj n'a pas bien entendu. Réessayez plus près du micro, ou écrivez.",
      VOICE_UNAVAILABLE: "La dictée n'est pas disponible pour le moment. Écrivez votre question.",
      VOICE_LIMIT: "Trop d'enregistrements pour le moment. Écrivez votre question.",
    },
  },
  ar: {
    start: 'قول سؤالك بالصوت',
    stop: 'وقّف التسجيل',
    recording: 'قاعد نسمع فيك…',
    working: 'قاعد نكتب في اللي قلتو…',
    problems: {
      MIC_BLOCKED: 'الميكرو مسكّر. حلّو في المتصفح، ولا اكتب سؤالك.',
      NOT_HEARD: 'نسوج ما سمعكش مليح. عاود قرّب للميكرو، ولا اكتب.',
      VOICE_UNAVAILABLE: 'الصوت موش خدّام توّا. اكتب سؤالك.',
      VOICE_LIMIT: 'برشا تسجيلات توّا. اكتب سؤالك.',
    },
  },
} satisfies Record<
  NasoujLocale,
  { problems: Record<VoiceProblem, string> } & Record<string, unknown>
>;
// Reading an answer aloud. The voice speaks standard Arabic, not a Tunisian accent.
const speakCopy: Record<
  NasoujLocale,
  { listen: string; stop: string; loading: string; problems: Record<SpeakProblem, string> }
> = {
  en: {
    listen: 'Listen',
    stop: 'Stop',
    loading: 'Preparing audio…',
    problems: {
      SPEAK_UNAVAILABLE: 'Listening is not available right now. Please try again later.',
      SPEAK_LIMIT: 'You have listened to many answers. Try again in an hour.',
    },
  },
  fr: {
    listen: 'Écouter',
    stop: 'Arrêter',
    loading: 'Préparation de l’audio…',
    problems: {
      SPEAK_UNAVAILABLE: 'L’écoute n’est pas disponible pour le moment. Réessayez plus tard.',
      SPEAK_LIMIT: 'Vous avez écouté beaucoup de réponses. Réessayez dans une heure.',
    },
  },
  ar: {
    listen: 'اسمع',
    stop: 'وقّف',
    loading: 'قاعد نحضّر الصوت…',
    problems: {
      SPEAK_UNAVAILABLE: 'السماع موش متوفر توا. عاود جرّب بعد شوية.',
      SPEAK_LIMIT: 'سمعت برشا أجوبة. عاود جرّب بعد ساعة.',
    },
  },
};
const MAX_SPOKEN_KEPT = 20; // answers whose audio stays in this tab for replay
const guideCopy = {
  en: 'Built-in guide',
  fr: 'Guide intégré',
  ar: 'الدليل اللي فيه',
};
const incompleteCopy = {
  en: 'Incomplete reply',
  fr: 'Réponse incomplète',
  ar: 'جواب ما كملش',
};
const chatCopy = {
  en: {
    new: 'New conversation',
    expand: 'Full screen',
    collapse: 'Small window',
    history: 'Your conversations',
    none: 'No saved conversations yet.',
    remove: 'Delete this conversation',
    keep: 'Keep my conversations on this device',
    keepNote: 'Saved in this browser only. Switching it off deletes them.',
    support: 'Help request from a Nasouj chat',
    supportAsked: 'I asked Nasouj',
    minimize: 'Minimize',
    voiceLanguage: 'Speech language',
    voiceNote: 'Automatic recognizes your language. Change it only if it gets it wrong.',
  },
  fr: {
    new: 'Nouvelle conversation',
    expand: 'Plein écran',
    collapse: 'Petite fenêtre',
    history: 'Vos conversations',
    none: 'Aucune conversation enregistrée.',
    remove: 'Supprimer cette conversation',
    keep: 'Garder mes conversations sur cet appareil',
    keepNote: 'Enregistrées dans ce navigateur seulement. Désactiver les supprime.',
    support: 'Demande d’aide depuis une conversation Nasouj',
    supportAsked: 'J’ai demandé à Nasouj',
    minimize: 'Réduire',
    voiceLanguage: 'Langue de la voix',
    voiceNote: 'Automatique reconnaît votre langue. Changez-la seulement en cas d’erreur.',
  },
  ar: {
    new: 'دردشة جديدة',
    expand: 'الشاشة الكل',
    collapse: 'شبّاك صغير',
    history: 'الدردشات متاعك',
    none: 'ما فما حتى دردشة محفوظة.',
    remove: 'امسح الدردشة هاذي',
    keep: 'خلّي الدردشات متاعي على الجهاز هذا',
    keepNote: 'يتحفظو في المتصفح هذا برك. كي تسكّرها يتمسحو.',
    support: 'طلب معاونة من دردشة مع نسوج',
    supportAsked: 'سألت نسوج',
    minimize: 'صغّر',
    voiceLanguage: 'لغة الصوت',
    voiceNote: 'الأوتوماتيك يعرف لغتك وحدو. بدّلها كان إذا غلط.',
  },
} satisfies Record<NasoujLocale, Record<string, string>>;

const newId = () =>
  typeof crypto !== 'undefined' && 'randomUUID' in crypto
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(36).slice(2)}`;

export function NasoujWidget({ role }: { role: NasoujRole }) {
  const [open, setOpen] = useState(false);
  // The widget's own text follows the platform's language; Nasouj answers in the language
  // the user writes in, whatever this is.
  const { locale } = useI18n();
  const [voiceLanguage, setVoiceLanguage] = useState<VoiceLanguage>('auto');
  const panel = useRef<HTMLElement>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState('');
  const [state, setState] = useState<'idle' | 'thinking' | 'answering'>('idle');
  const [tool, setTool] = useState<AssistantActivity | null>(null);
  const [file, setFile] = useState<AssistantUploadView | null>(null);
  const [uploading, setUploading] = useState(false);
  const picker = useRef<HTMLInputElement>(null);
  const [voice, setVoice] = useState<'idle' | 'recording' | 'working'>('idle');
  const [seconds, setSeconds] = useState(0);
  const [canSpeak, setCanSpeak] = useState(false);
  const [canListen, setCanListen] = useState(false);
  // The answer being read aloud: its message id, and whether the audio is still loading.
  const [speaking, setSpeaking] = useState<{ id: number; loading: boolean } | null>(null);
  const player = useRef<HTMLAudioElement | null>(null);
  const spoken = useRef(new Map<string, string>()); // answer text -> object URL of its MP3
  const listenTurn = useRef(0); // a newer click cancels an older one still loading
  const recording = useRef<Awaited<ReturnType<typeof startRecording>> | null>(null);
  const nextId = useRef(1);
  const active = useRef<AbortController | null>(null);
  const history = useRef<AssistantChat['messages']>([]);
  const [error, setError] = useState('');
  const [expanded, setExpanded] = useState(false);
  const [online, setOnline] = useState<boolean | null>(null);
  const [userId, setUserId] = useState('');
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [keep, setKeep] = useState(true);
  const conversationId = useRef(newId());
  const unsaved = useRef(false); // an answer finished since the last save
  // Picked after mount (random), so the server and browser render the same first frame.
  const [suggestions, setSuggestions] = useState<ReturnType<typeof nasoujSuggestions>>([]);
  const log = useRef<HTMLDivElement>(null);
  const launcher = useRef<HTMLButtonElement>(null);
  const input = useRef<HTMLInputElement>(null);

  useEffect(
    () => () => {
      active.current?.abort();
      recording.current?.cancel();
      player.current?.pause();
      for (const url of spoken.current.values()) URL.revokeObjectURL(url);
    },
    [],
  );
  useEffect(() => {
    setCanSpeak(voiceSupported());
    setCanListen(speechSupported());
    const saved = window.localStorage?.getItem(VOICE_KEY);
    if (saved && voiceLanguages.some((v) => v.id === saved))
      setVoiceLanguage(saved as VoiceLanguage);
  }, []);
  // A click on the page outside the small window hides it (the conversation is kept), but
  // never while Nasouj answers, a recording runs, or something is typed or attached.
  const canHide =
    !expanded &&
    state === 'idle' &&
    voice === 'idle' &&
    !speaking &&
    !uploading &&
    !file &&
    !draft.trim();
  useEffect(() => {
    if (!open || !canHide) return;
    const outside = (event: PointerEvent) => {
      const target = event.target as Node | null;
      if (target && !panel.current?.contains(target) && !launcher.current?.contains(target))
        setOpen(false);
    };
    document.addEventListener('pointerdown', outside);
    return () => document.removeEventListener('pointerdown', outside);
  }, [open, canHide]);
  // Count the seconds while recording and stop at the limit.
  useEffect(() => {
    if (voice !== 'recording') return;
    const started = Date.now();
    setSeconds(0);
    const timer = setInterval(() => {
      const elapsed = Math.floor((Date.now() - started) / 1000);
      setSeconds(elapsed);
      if (elapsed >= MAX_RECORDING_SECONDS) void stopVoice();
    }, 250);
    return () => clearInterval(timer);
  }, [voice]);
  useEffect(() => {
    if (log.current) log.current.scrollTop = log.current.scrollHeight;
  });
  useEffect(() => {
    if (open) input.current?.focus();
  }, [open]);
  // Save once an answer has finished and the chat is idle again.
  useEffect(() => {
    if (state !== 'idle' || !unsaved.current) return;
    unsaved.current = false;
    remember(messages);
  });
  // On opening: is a worker listening, and whose saved conversations to show.
  useEffect(() => {
    if (!open) return;
    setSuggestions(nasoujSuggestions(role));
    let live = true;
    apiFetch<{ online: boolean }>('/api/v1/assistant/status')
      .then((status) => live && setOnline(status.online))
      .catch(() => live && setOnline(false));
    if (!userId)
      apiFetch<MeView>('/api/v1/me')
        .then((me) => {
          if (!live) return;
          setUserId(me.user.id);
          setKeep(keepConversations(me.user.id));
          setConversations(loadConversations(me.user.id));
        })
        .catch(() => {});
    return () => {
      live = false;
    };
  }, [open, role, userId]);

  function cancel() {
    active.current?.abort();
    active.current = null;
    setState('idle');
  }
  async function startVoice() {
    if (voice !== 'idle' || state !== 'idle') return;
    setError('');
    try {
      recording.current = await startRecording();
      setVoice('recording');
    } catch {
      setError(voiceCopy[locale].problems.MIC_BLOCKED);
    }
  }
  async function stopVoice() {
    const current = recording.current;
    if (!current) return;
    recording.current = null;
    setVoice('working');
    try {
      const result = await transcribeVoice(
        await current.stop(),
        voiceLanguage === 'auto' ? locale : voiceLanguage,
        voiceLanguage === 'en' || voiceLanguage === 'fr',
      );
      if ('problem' in result) setError(voiceCopy[locale].problems[result.problem]);
      // The user reads and fixes the text before sending: nothing is sent automatically.
      else setDraft((d) => `${d.trim() ? `${d.trim()} ` : ''}${result.text}`.slice(0, 500));
    } catch {
      setError(voiceCopy[locale].problems.NOT_HEARD);
    } finally {
      setVoice('idle');
      input.current?.focus();
    }
  }
  function stopListening() {
    listenTurn.current++;
    player.current?.pause();
    player.current = null;
    setSpeaking(null);
  }
  // Reads one answer aloud; the same button stops it. Audio is fetched once per answer text.
  async function listen(message: Message) {
    if (speaking?.id === message.id) {
      stopListening();
      return;
    }
    stopListening();
    const turn = listenTurn.current;
    setError('');
    let url = spoken.current.get(message.text);
    if (!url) {
      setSpeaking({ id: message.id, loading: true });
      const result = await speakAnswer(message.text);
      if (turn !== listenTurn.current) {
        if ('url' in result) URL.revokeObjectURL(result.url);
        return;
      }
      if ('problem' in result) {
        setSpeaking(null);
        setError(speakCopy[locale].problems[result.problem]);
        return;
      }
      url = result.url;
      spoken.current.set(message.text, url);
      if (spoken.current.size > MAX_SPOKEN_KEPT) {
        const [oldest, oldUrl] = spoken.current.entries().next().value as [string, string];
        spoken.current.delete(oldest);
        URL.revokeObjectURL(oldUrl);
      }
    }
    const audio = new Audio(url);
    player.current = audio;
    const finished = () => {
      if (player.current === audio) {
        player.current = null;
        setSpeaking(null);
      }
    };
    audio.onended = finished;
    audio.onerror = finished;
    setSpeaking({ id: message.id, loading: false });
    try {
      await audio.play();
    } catch {
      finished();
    }
  }
  // Hides the window. Everything stays: the answer still arriving, the cards and their state.
  function close() {
    stopListening(); // nothing keeps talking out of sight
    recording.current?.cancel(); // the microphone never stays on out of sight
    recording.current = null;
    setVoice('idle');
    setOpen(false);
    requestAnimationFrame(() => launcher.current?.focus());
  }
  function clear() {
    cancel();
    stopListening();
    history.current = [];
    conversationId.current = newId();
    setFile(null);
    setMessages([]);
    setError('');
    setSuggestions(nasoujSuggestions(role));
    input.current?.focus();
  }
  function remember(shown: Message[]) {
    if (!userId) return;
    const first = shown.find((m) => m.from === 'user');
    setConversations(
      saveConversation(userId, {
        id: conversationId.current,
        title: titleOf(first?.text ?? ''),
        updatedAt: Date.now(),
        // Cards are never saved: a proposal is confirmed where it was made, or not at all.
        messages: shown
          .filter((m) => m.text || m.image)
          .map(({ id, from, text, file, image, guide }) => ({
            id,
            from,
            text,
            file,
            image,
            guide,
          })),
        history: history.current,
      }),
    );
  }
  function reopen(conversation: Conversation) {
    cancel();
    stopListening();
    conversationId.current = conversation.id;
    history.current = conversation.history;
    setMessages(conversation.messages.map((m) => ({ ...m, complete: true })));
    nextId.current = Math.max(0, ...conversation.messages.map((m) => m.id)) + 1;
    setFile(null);
    setError('');
  }
  function forget(id: string) {
    if (!userId) return;
    setConversations(deleteConversation(userId, id));
    if (id === conversationId.current) clear();
  }
  function toggleKeep(value: boolean) {
    setKeep(value);
    if (!userId) return;
    setKeepConversations(userId, value);
    setConversations(value ? loadConversations(userId) : []);
  }
  // "Talk to a person": the support form opens with this chat's questions filled in.
  function supportHref() {
    const asked = messages
      .filter((m) => m.from === 'user')
      .slice(-3)
      .map((m) => m.text.replace(/\s+/g, ' ').slice(0, 300));
    if (role === 'artisane')
      return asked.length
        ? `/support/help?${new URLSearchParams({ text: asked.join(' / ').slice(0, 1000) })}`
        : '/support/help';
    if (!asked.length) return '/support/cases';
    const query = new URLSearchParams({
      subject: chatCopy[locale].support,
      description: `${chatCopy[locale].supportAsked}: ${asked.join(' / ')}`.slice(0, 2000),
    });
    return `/support/cases?${query}`;
  }
  async function ask(question: string) {
    const attached = file;
    const text = question.trim() || (attached ? fileCopy[locale].ask : '');
    if (!text || active.current || uploading) return;
    setFile(null);
    const controller = new AbortController();
    active.current = controller;
    setDraft('');
    setError('');
    const userId = nextId.current++;
    const id = nextId.current++;
    setMessages((current) => [
      ...current,
      { id: userId, from: 'user', text, file: attached?.filename },
      { id, from: 'nasouj', text: '', complete: false },
    ]);
    setState('thinking');
    setTool(null);
    // Only successful turns enter context; discarded/failed partial replies remain display-only.
    let context = history.current.slice(-8);
    while (context.reduce((n, m) => n + m.content.length, 0) + text.length > 16000)
      context = context.slice(2);
    const request: AssistantChat = {
      language: locale,
      messages: [...context, { role: 'user', content: text }],
      ...(attached ? { attachments: [{ id: attached.id }] } : {}),
    };
    let answer = '';
    let drawn = '';
    try {
      await streamAssistant(
        request,
        controller.signal,
        (delta) => {
          if (active.current !== controller) return;
          answer += delta;
          setState('answering');
          setMessages((current) => current.map((m) => (m.id === id ? { ...m, text: answer } : m)));
        },
        (name) => {
          if (active.current === controller) setTool(name);
        },
        (image) => {
          if (active.current !== controller) return;
          drawn = image;
          setMessages((current) => current.map((m) => (m.id === id ? { ...m, image } : m)));
        },
        (action) => {
          if (active.current !== controller) return;
          setMessages((current) =>
            current.map((m) =>
              m.id === id ? { ...m, actions: [...(m.actions ?? []), action] } : m,
            ),
          );
        },
      );
      if (active.current === controller) {
        setOnline(true);
        setMessages((current) => current.map((m) => (m.id === id ? { ...m, complete: true } : m)));
        // The file is read for this turn only; later turns keep just the conversation text.
        // A drawn picture stays usable in later turns ("order it"): Nasouj reads its id from
        // this line. The website only accepts the buyer's own image, whatever the id.
        const note = drawn ? `\n[gift idea image: ${drawn}]` : '';
        history.current = [
          ...request.messages,
          {
            role: 'assistant',
            content: answer.slice(0, 2000 - note.length) + note,
          },
        ];
        unsaved.current = true;
      }
    } catch (cause) {
      if (!controller.signal.aborted && active.current === controller) {
        if (cause instanceof Error && cause.message === 'ASSISTANT_GUIDE_FALLBACK') {
          const guide = nasoujReply(role, locale, text);
          setOnline(false);
          unsaved.current = true;
          setMessages((current) =>
            current.map((m) =>
              m.id === id ? { ...m, text: guide, complete: true, guide: true } : m,
            ),
          );
        } else {
          setError(errorCopy[locale]);
        }
      }
    } finally {
      if (active.current === controller) {
        active.current = null;
        setState('idle');
        setTool(null);
      }
    }
  }
  async function attach(event: ChangeEvent<HTMLInputElement>) {
    const chosen = event.target.files?.[0];
    event.target.value = '';
    if (!chosen || uploading) return;
    setError('');
    setUploading(true);
    try {
      const result = await uploadAssistantFile(chosen);
      if ('problem' in result) setError(fileCopy[locale].problems[result.problem]);
      else setFile(result);
    } finally {
      setUploading(false);
      input.current?.focus();
    }
  }
  function submit(event: FormEvent) {
    event.preventDefault();
    ask(draft);
  }

  const dir = locale === 'ar' ? 'rtl' : 'ltr';
  const c = chatCopy[locale];
  function chooseVoice(value: VoiceLanguage) {
    setVoiceLanguage(value);
    window.localStorage?.setItem(VOICE_KEY, value);
  }
  // The panel stays mounted while hidden, so reopening shows exactly what was there.
  return (
    <>
      {!open && (
        <button
          ref={launcher}
          type="button"
          className="nasouj-launcher"
          onClick={() => setOpen(true)}
          aria-label={nasoujCopy.open[locale]}
        >
          <Image src={nasoujArt.poses.wave} alt="" width={72} height={97} />
          <span>Nasouj</span>
        </button>
      )}
      <section
        ref={panel}
        hidden={!open}
        className={`nasouj-panel${expanded ? ' nasouj-expanded' : ''}`}
        aria-label="Nasouj assistant"
        onKeyDown={(event) => {
          if (event.key !== 'Escape') return;
          if (expanded) setExpanded(false);
          else close();
        }}
      >
        {expanded && (
          <aside className="nasouj-sidebar" dir={dir} lang={locale} aria-label={c.history}>
            <button type="button" className="nasouj-new" onClick={clear}>
              <Plus aria-hidden="true" size={16} />
              {c.new}
            </button>
            <h2>{c.history}</h2>
            {keep && conversations.length === 0 && <p className="nasouj-muted">{c.none}</p>}
            <ul className="nasouj-conversations">
              {conversations.map((conversation) => (
                <li key={conversation.id}>
                  <button
                    type="button"
                    aria-current={conversation.id === conversationId.current ? 'true' : undefined}
                    disabled={state !== 'idle'}
                    onClick={() => reopen(conversation)}
                    dir="auto"
                  >
                    <MessageSquare aria-hidden="true" size={14} />
                    <span>{conversation.title}</span>
                  </button>
                  <button
                    type="button"
                    className="nasouj-forget"
                    aria-label={`${c.remove}: ${conversation.title}`}
                    title={c.remove}
                    disabled={state !== 'idle'}
                    onClick={() => forget(conversation.id)}
                  >
                    <Trash2 aria-hidden="true" size={14} />
                  </button>
                </li>
              ))}
            </ul>
            {canSpeak && (
              <label className="nasouj-voice">
                <span>{c.voiceLanguage}</span>
                <select
                  value={voiceLanguage}
                  onChange={(event) => chooseVoice(event.target.value as VoiceLanguage)}
                >
                  {voiceLanguages.map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.name[locale]}
                    </option>
                  ))}
                </select>
                <small>{c.voiceNote}</small>
              </label>
            )}
            <label className="nasouj-keep">
              <input
                type="checkbox"
                checked={keep}
                disabled={!userId}
                onChange={(event) => toggleKeep(event.target.checked)}
              />
              <span>
                {c.keep}
                <small>{c.keepNote}</small>
              </span>
            </label>
          </aside>
        )}
        <div className="nasouj-main">
          <header className="nasouj-panel-header">
            <Image src={nasoujArt.avatar} alt="" width={40} height={40} />
            <div className="nasouj-panel-title">
              <strong>Nasouj</strong>
              {online !== null && (
                <span className={online ? 'nasouj-online' : 'nasouj-offline'} role="status">
                  {online ? nasoujCopy.connected[locale] : nasoujCopy.offline[locale]}
                </span>
              )}
            </div>
            {!expanded && (
              <button
                type="button"
                className="nasouj-close"
                onClick={clear}
                aria-label={c.new}
                title={c.new}
              >
                <Plus aria-hidden="true" size={18} />
              </button>
            )}
            <button
              type="button"
              className="nasouj-close"
              onClick={() => setExpanded((value) => !value)}
              aria-label={expanded ? c.collapse : c.expand}
              title={expanded ? c.collapse : c.expand}
              aria-pressed={expanded}
            >
              {expanded ? (
                <Minimize2 aria-hidden="true" size={18} />
              ) : (
                <Maximize2 aria-hidden="true" size={18} />
              )}
            </button>
            <button
              type="button"
              className="nasouj-close"
              onClick={close}
              aria-label={nasoujCopy.close[locale]}
            >
              <X aria-hidden="true" size={18} />
            </button>
          </header>
          <div
            className="nasouj-log"
            ref={log}
            role="log"
            aria-live="polite"
            dir={dir}
            lang={locale}
          >
            <div className="nasouj-welcome">
              <Image
                src={state === 'thinking' ? nasoujArt.poses.thinking : nasoujArt.poses.wave}
                alt=""
                width={72}
                height={97}
              />
              <p className="nasouj-bubble nasouj-from-nasouj">{nasoujCopy.greeting[locale]}</p>
            </div>
            {messages.map((message) => (
              <div key={message.id} className="nasouj-message">
                {(message.text || !message.image) &&
                  (message.from === 'nasouj' ? (
                    <div className="nasouj-bubble nasouj-from-nasouj nasouj-rich">
                      <NasoujText text={message.text} />
                    </div>
                  ) : (
                    <p className="nasouj-bubble nasouj-from-user">{message.text}</p>
                  ))}
                {message.image && (
                  <figure className="nasouj-idea" dir={dir} lang={locale}>
                    <Image
                      // Kept 24 hours: in an older saved chat the picture is gone, so hide it.
                      onError={(event) => {
                        event.currentTarget.style.display = 'none';
                      }}
                      src={`/api/v1/assistant/uploads/${message.image}`}
                      alt={ideaCopy[locale].label}
                      width={240}
                      height={240}
                      unoptimized
                    />
                    <figcaption>{ideaCopy[locale].label}</figcaption>
                    <Link href={`/custom-request?idea=${message.image}`}>
                      {ideaCopy[locale].use}
                    </Link>
                  </figure>
                )}
                {message.actions?.map((action) => (
                  <NasoujActionCard key={JSON.stringify(action)} action={action} locale={locale} />
                ))}
                {message.file && (
                  <small className="nasouj-file-note" dir="auto">
                    <FileText aria-hidden="true" size={14} />
                    {message.file}
                  </small>
                )}
                {canListen &&
                  message.from === 'nasouj' &&
                  message.complete === true &&
                  !message.guide &&
                  message.text.trim() &&
                  !isLatinDerja(message.text) && (
                    <button
                      type="button"
                      className="nasouj-listen"
                      onClick={() => void listen(message)}
                      aria-pressed={speaking?.id === message.id}
                      dir={dir}
                      lang={locale}
                    >
                      {speaking?.id === message.id && speaking.loading ? (
                        <LoaderCircle aria-hidden="true" size={14} className="nasouj-spin" />
                      ) : speaking?.id === message.id ? (
                        <Square aria-hidden="true" size={12} />
                      ) : (
                        <Volume2 aria-hidden="true" size={14} />
                      )}
                      {speaking?.id === message.id
                        ? speaking.loading
                          ? speakCopy[locale].loading
                          : speakCopy[locale].stop
                        : speakCopy[locale].listen}
                    </button>
                  )}
                {message.guide && <small>{guideCopy[locale]}</small>}
                {message.complete === false && state === 'idle' && (
                  <small>{incompleteCopy[locale]}</small>
                )}
              </div>
            ))}
            {state === 'thinking' && (
              <p className="nasouj-bubble nasouj-from-nasouj nasouj-typing">
                <i />
                <i />
                <i />
                {tool ? (
                  <span className="nasouj-status" role="status" dir={dir} lang={locale}>
                    {toolCopy[locale][tool]}
                  </span>
                ) : (
                  <span className="sr-only">Nasouj is typing</span>
                )}
              </p>
            )}
          </div>
          {error && (
            <p className="nasouj-error" role="alert" dir={dir} lang={locale}>
              {error}
            </p>
          )}
          {messages.length === 0 && suggestions.length > 0 && (
            <div className="nasouj-suggestions" dir={dir} lang={locale}>
              {suggestions.map((question) => (
                <button
                  key={question.en}
                  type="button"
                  disabled={state !== 'idle'}
                  onClick={() => ask(question[locale])}
                >
                  {question[locale]}
                </button>
              ))}
            </div>
          )}
          {(file || uploading) && (
            <div className="nasouj-file" dir={dir} lang={locale}>
              <FileText aria-hidden="true" size={16} />
              <span dir="auto">{file ? file.filename : fileCopy[locale].uploading}</span>
              {file && (
                <button
                  type="button"
                  className="nasouj-file-remove"
                  onClick={() => setFile(null)}
                  aria-label={fileCopy[locale].remove}
                >
                  <X aria-hidden="true" size={14} />
                </button>
              )}
            </div>
          )}
          {voice !== 'idle' && (
            <div className="nasouj-file" dir={dir} lang={locale} role="status">
              <Mic aria-hidden="true" size={16} className="nasouj-mic-live" />
              <span>
                {voice === 'recording'
                  ? `${voiceCopy[locale].recording} 0:${String(seconds).padStart(2, '0')} / 0:${MAX_RECORDING_SECONDS}`
                  : voiceCopy[locale].working}
              </span>
            </div>
          )}
          <form className="nasouj-form" onSubmit={submit} dir={dir} lang={locale}>
            <input
              ref={picker}
              type="file"
              hidden
              accept={assistantUploadMimes.join(',')}
              onChange={attach}
              aria-hidden="true"
              tabIndex={-1}
            />
            <button
              type="button"
              className="nasouj-attach"
              disabled={state !== 'idle' || uploading}
              onClick={() => picker.current?.click()}
              aria-label={fileCopy[locale].attach}
              title={fileCopy[locale].attach}
            >
              <Paperclip aria-hidden="true" size={18} />
            </button>
            {canSpeak && (
              <button
                type="button"
                className="nasouj-attach"
                disabled={state !== 'idle' || uploading || voice === 'working'}
                aria-pressed={voice === 'recording'}
                onClick={() => (voice === 'recording' ? stopVoice() : startVoice())}
                aria-label={
                  voice === 'recording' ? voiceCopy[locale].stop : voiceCopy[locale].start
                }
                title={voice === 'recording' ? voiceCopy[locale].stop : voiceCopy[locale].start}
              >
                {voice === 'recording' ? (
                  <Square aria-hidden="true" size={16} />
                ) : (
                  <Mic aria-hidden="true" size={18} />
                )}
              </button>
            )}
            <input
              ref={input}
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              placeholder={nasoujCopy.placeholder[locale]}
              aria-label={nasoujCopy.placeholder[locale]}
              maxLength={500}
              dir="auto"
            />
            <button
              type="submit"
              disabled={
                (!draft.trim() && !file) || state !== 'idle' || uploading || voice !== 'idle'
              }
              aria-label={nasoujCopy.send[locale]}
            >
              <Send aria-hidden="true" size={18} />
            </button>
          </form>
          <Link className="nasouj-support" href={supportHref()} dir={dir} lang={locale}>
            {supportLabel[locale]}
          </Link>
        </div>
      </section>
    </>
  );
}
