// Scripted answers, used when live Nasouj is offline, and the suggested questions.

export type NasoujRole =
  | 'welcome'
  | 'buyer'
  | 'association'
  | 'operator'
  | 'coordinator'
  | 'finance'
  | 'artisane';
export type NasoujLocale = 'en' | 'fr' | 'ar';

type Localized = Record<NasoujLocale, string>;
export type NasoujTopic = {
  question: Localized;
  answer: Localized;
  keywords: string[];
};

export const nasoujCopy = {
  greeting: {
    en: 'Hello, I am Nasouj! How can I help you today?',
    fr: 'Bonjour, je suis Nasouj ! Comment puis-je vous aider ?',
    ar: 'عسلامة، أنا نسوج! كيفاش نجم نعاونك اليوم؟',
  },
  placeholder: {
    en: 'Ask Nasouj a question',
    fr: 'Posez votre question à Nasouj',
    ar: 'اسأل نسوج',
  },
  send: { en: 'Send', fr: 'Envoyer', ar: 'ابعث' },
  fallback: {
    en: 'I am in preview, so I can only answer the suggested questions for now.',
    fr: 'Je suis en aperçu : pour l’instant, je réponds seulement aux questions suggérées.',
    ar: 'أنا في مرحلة المعاينة، لذلك أجيب الآن عن الأسئلة المقترحة فقط.',
  },
  connected: { en: 'Connected', fr: 'Connecté', ar: 'متّصل' },
  offline: {
    en: 'Offline: built-in guide only',
    fr: 'Hors ligne : guide intégré seulement',
    ar: 'موش متّصل: الدليل اللي فيه برك',
  },
  open: { en: 'Open Nasouj assistant', fr: 'Ouvrir l’assistant Nasouj', ar: 'حلّ نسوج' },
  close: { en: 'Close Nasouj', fr: 'Fermer Nasouj', ar: 'سكّر نسوج' },
} satisfies Record<string, Localized>;

export const nasoujTopics: Record<NasoujRole, NasoujTopic[]> = {
  welcome: [
    {
      keywords: ['start', 'create', 'join', 'commencer', 'créer', 'بدء', 'إنشاء'],
      question: {
        en: 'How do I get started?',
        fr: 'Comment commencer ?',
        ar: 'كيف أبدأ؟',
      },
      answer: {
        en: 'Choose whether you are creating a company or an association, fill in the short form and add your proof. Our team reviews it and emails you a welcome.',
        fr: 'Choisissez de créer une entreprise ou une association, remplissez le court formulaire et ajoutez votre justificatif. Notre équipe l’étudie et vous envoie un e-mail de bienvenue.',
        ar: 'اختر إنشاء شركة أو جمعية، واملأ النموذج القصير وأضف إثباتك. يراجعه فريقنا ويرسل إليك رسالة ترحيب.',
      },
    },
    {
      keywords: ['proof', 'document', 'pdf', 'justificatif', 'إثبات', 'وثيقة'],
      question: {
        en: 'What counts as proof?',
        fr: 'Quel justificatif fournir ?',
        ar: 'ما الذي يعد إثباتا؟',
      },
      answer: {
        en: 'A PDF showing that you can act for your organization, like an authorization letter or a registration document with your name.',
        fr: 'Un PDF montrant que vous pouvez agir pour votre organisation, comme une lettre d’autorisation ou un document d’enregistrement à votre nom.',
        ar: 'ملف PDF يبين أنه يمكنك التصرف باسم مؤسستك، مثل رسالة تفويض أو وثيقة تسجيل تحمل اسمك.',
      },
    },
  ],
  buyer: [
    {
      keywords: ['order', 'buy', 'cart', 'commande', 'panier', 'طلب', 'سلة'],
      question: {
        en: 'How do I place an order?',
        fr: 'Comment passer une commande ?',
        ar: 'كيف أقدم طلبا؟',
      },
      answer: {
        en: 'Add products from the Catalog to your cart, check your billing and delivery details, then send your request. You can download a pro forma invoice first.',
        fr: 'Ajoutez des produits du Catalogue à votre panier, vérifiez vos informations de facturation et de livraison, puis envoyez votre demande. Vous pouvez d’abord télécharger une facture pro forma.',
        ar: 'أضف المنتجات من الكتالوج إلى سلتك، وتحقق من بيانات الفوترة والتسليم، ثم أرسل طلبك. يمكنك أولا تنزيل فاتورة مبدئية.',
      },
    },
    {
      keywords: ['custom', 'special', 'logo', 'personnalisé', 'مخصص'],
      question: {
        en: 'Can I ask for something custom?',
        fr: 'Puis-je demander un produit sur mesure ?',
        ar: 'هل يمكنني طلب منتج مخصص؟',
      },
      answer: {
        en: 'Yes. Open Custom request, add a photo and a description, and NASJ sends you a price. Work only starts once you accept it.',
        fr: 'Oui. Ouvrez Demande personnalisée, ajoutez une photo et une description, et NASJ vous envoie un prix. Le travail commence seulement après votre accord.',
        ar: 'نعم. افتح الطلب المخصص وأضف صورة ووصفا، وسترسل إليك نسج سعرا. لا يبدأ العمل إلا بعد موافقتك.',
      },
    },
    {
      keywords: ['track', 'status', 'cancel', 'suivre', 'annuler', 'تتبع', 'إلغاء'],
      question: {
        en: 'How do I track or cancel an order?',
        fr: 'Comment suivre ou annuler une commande ?',
        ar: 'كيف أتابع طلبا أو ألغيه؟',
      },
      answer: {
        en: 'Open it in Your orders to follow each step and see who is delivering it. You can cancel with the red button until the order is approved.',
        fr: 'Ouvrez-la dans Vos commandes pour suivre chaque étape et voir qui la livre. Vous pouvez l’annuler avec le bouton rouge jusqu’à son approbation.',
        ar: 'افتحه في طلباتك لمتابعة كل خطوة ومعرفة من يسلمه. يمكنك إلغاؤه بالزر الأحمر إلى أن تتم الموافقة عليه.',
      },
    },
  ],
  // A woman artisan with her own login. Arabic is Tunisian Derja: she is the reader.
  artisane: [
    {
      keywords: ['work', 'order', 'travail', 'commande', 'خدمة', 'كوموند', 'خدمتي'],
      question: {
        en: 'What am I working on?',
        fr: 'Sur quoi je travaille ?',
        ar: 'شنوّة الخدمة اللي عندي توّا؟',
      },
      answer: {
        en: 'Open My work: each order you work on is there, with its step, the quantity and the date.',
        fr: 'Ouvrez Mon travail : chaque commande sur laquelle vous travaillez y est, avec son étape, la quantité et la date.',
        ar: 'حلّي "عملي": تلقاي فيها كل كوموند تخدمي فيها، المرحلة متاعها، الكمية والتاريخ.',
      },
    },
    {
      keywords: ['pay', 'money', 'paid', 'paiement', 'argent', 'فلوس', 'خلصوني', 'خلاص'],
      question: {
        en: 'Was I paid?',
        fr: 'Est-ce que j’ai été payée ?',
        ar: 'خلّصوني ولا مازال؟',
      },
      answer: {
        en: 'My work shows your pay for each order and whether your association recorded it as paid.',
        fr: 'Mon travail montre votre paie pour chaque commande et si votre association l’a enregistrée comme payée.',
        ar: '"عملي" توريك الفلوس متاعك في كل كوموند، وإذا الجمعية سجّلت اللي خلصتك ولا لا.',
      },
    },
  ],
  association: [
    {
      keywords: ['request', 'accept', 'demande', 'accepter', 'طلب', 'قبول'],
      question: {
        en: 'What do I do with a new request?',
        fr: 'Que faire d’une nouvelle demande ?',
        ar: 'ماذا أفعل بطلب جديد؟',
      },
      answer: {
        en: 'Open it in Requests and choose Accept or Decline. After you accept, assign the artisanes who agreed to the work and set an estimated finish date.',
        fr: 'Ouvrez-la dans Demandes et choisissez Accepter ou Refuser. Ensuite, désignez les artisanes qui ont accepté le travail et indiquez une date de fin estimée.',
        ar: 'افتحه في الطلبات واختر قبول أو رفض. بعد القبول، عيّن الحرفيات اللواتي وافقن على العمل وحدد تاريخ الانتهاء المتوقع.',
      },
    },
    {
      keywords: ['product', 'sheet', 'excel', 'produit', 'منتج'],
      question: {
        en: 'How do I add my products?',
        fr: 'Comment ajouter mes produits ?',
        ar: 'كيف أضيف منتجاتي؟',
      },
      answer: {
        en: 'In Your products, use Add product for one item or Upload a sheet for many. NASJ finance checks each price and the pay before it reaches the catalog.',
        fr: 'Dans Vos produits, utilisez Ajouter un produit pour un article ou Importer un fichier pour plusieurs. La finance de NASJ vérifie chaque prix et la rémunération avant la publication.',
        ar: 'في منتجاتك، استخدم إضافة منتج لعنصر واحد أو رفع ملف لعدة عناصر. تتحقق مالية نسج من كل سعر ومن الأجر قبل ظهوره في الكتالوج.',
      },
    },
    {
      keywords: ['pay', 'payment', 'proof', 'paiement', 'أجر', 'دفع'],
      question: {
        en: 'How do I record an artisane’s payment?',
        fr: 'Comment enregistrer le paiement d’une artisane ?',
        ar: 'كيف أسجل دفع أجر حرفية؟',
      },
      answer: {
        en: 'Open the order, find her under Artisanes on this order, choose Record payment and add your proof. NASJ finance then checks it.',
        fr: 'Ouvrez la commande, trouvez-la dans la liste des artisanes, choisissez Enregistrer le paiement et ajoutez votre justificatif. La finance de NASJ le vérifie ensuite.',
        ar: 'افتح الطلب، وابحث عنها في قائمة الحرفيات، واختر تسجيل الدفع وأضف الإثبات. ثم تتحقق منه مالية نسج.',
      },
    },
  ],
  operator: [
    {
      keywords: ['review', 'accept', 'proof', 'vérifier', 'مراجعة', 'قبول'],
      question: {
        en: 'How do I review an application?',
        fr: 'Comment étudier une candidature ?',
        ar: 'كيف أراجع طلب انضمام؟',
      },
      answer: {
        en: 'Open Companies and associations, read the proof PDF, then choose Review. Accepted organizations get a welcome email automatically.',
        fr: 'Ouvrez Entreprises et associations, lisez le PDF justificatif, puis choisissez Examiner. Les organisations acceptées reçoivent automatiquement un e-mail de bienvenue.',
        ar: 'افتح الشركات والجمعيات، واقرأ ملف الإثبات، ثم اختر مراجعة. تتلقى المؤسسات المقبولة رسالة ترحيب تلقائيا.',
      },
    },
  ],
  coordinator: [
    {
      keywords: ['request', 'send', 'association', 'demande', 'envoyer', 'طلب', 'جمعية'],
      question: {
        en: 'How do I handle a new request?',
        fr: 'Comment traiter une nouvelle demande ?',
        ar: 'كيف أعالج طلبا جديدا؟',
      },
      answer: {
        en: 'Open it in Requests and send it to an association. Catalog orders already suggest the right one, and you can see each association’s crafts and rating.',
        fr: 'Ouvrez-la dans Demandes et envoyez-la à une association. Les commandes du catalogue suggèrent déjà la bonne, et vous voyez les métiers et la note de chacune.',
        ar: 'افتحه في الطلبات وأرسله إلى جمعية. تقترح طلبات الكتالوج الجمعية المناسبة، ويمكنك رؤية حرف كل جمعية وتقييمها.',
      },
    },
    {
      keywords: ['quality', 'ship', 'qr', 'qualité', 'expédier', 'جودة', 'شحن'],
      question: {
        en: 'What happens when a package reaches NASJ?',
        fr: 'Que se passe-t-il quand un colis arrive chez NASJ ?',
        ar: 'ماذا يحدث عند وصول طرد إلى نسج؟',
      },
      answer: {
        en: 'Mark it as received and check its quality. If it passes, add the delivery details to create its QR code and ship it to the company.',
        fr: 'Marquez-le comme reçu et vérifiez sa qualité. S’il est conforme, ajoutez les informations de livraison pour créer son code QR et l’expédier à l’entreprise.',
        ar: 'سجل استلامه وافحص جودته. إذا اجتاز الفحص، أضف بيانات التسليم لإنشاء رمز QR وشحنه إلى الشركة.',
      },
    },
  ],
  finance: [
    {
      keywords: ['price', 'fair', 'pay', 'prix', 'سعر', 'أجر'],
      question: {
        en: 'How do I check a price?',
        fr: 'Comment vérifier un prix ?',
        ar: 'كيف أتحقق من سعر؟',
      },
      answer: {
        en: 'Open Prices and invoices. Each product shows its price, the artisanes’ pay and their share, with a flag when the share is below the minimum.',
        fr: 'Ouvrez Prix et factures. Chaque produit affiche son prix, la rémunération des artisanes et leur part, avec une alerte si cette part est sous le minimum.',
        ar: 'افتح الأسعار والفواتير. يعرض كل منتج سعره وأجر الحرفيات وحصتهن، مع تنبيه إذا كانت الحصة أقل من الحد الأدنى.',
      },
    },
    {
      keywords: ['invoice', 'payment', 'facture', 'paiement', 'فاتورة', 'دفع'],
      question: {
        en: 'What about invoices and payments?',
        fr: 'Et les factures et les paiements ?',
        ar: 'ماذا عن الفواتير والمدفوعات؟',
      },
      answer: {
        en: 'Use the other tabs to check each invoice and to open the proof of each artisane’s payment. Customer payments are not collected yet.',
        fr: 'Utilisez les autres onglets pour vérifier chaque facture et ouvrir le justificatif de paiement de chaque artisane. Les paiements des clients ne sont pas encore encaissés.',
        ar: 'استخدم علامات التبويب الأخرى للتحقق من كل فاتورة وفتح إثبات دفع أجر كل حرفية. لا يتم تحصيل مدفوعات العملاء بعد.',
      },
    },
  ],
};

// More questions for the suggestions, which only live Nasouj answers (they read the user's own
// data). The widget shows a few at random from these and the topics above, until the first
// message. Arabic is Tunisian Derja.
export const nasoujStarters: Record<NasoujRole, Localized[]> = {
  welcome: [
    {
      en: 'What does NASJ do?',
      fr: 'Que fait NASJ ?',
      ar: 'شنوّة تعمل NASJ؟',
    },
    {
      en: 'How long does approval take?',
      fr: 'Combien de temps prend la validation ?',
      ar: 'قدّاش تاخو الموافقة؟',
    },
  ],
  buyer: [
    {
      en: 'Where are my orders?',
      fr: 'Où en sont mes commandes ?',
      ar: 'وين وصلت الطلبيات متاعي؟',
    },
    {
      en: 'What is in my cart?',
      fr: 'Qu’y a-t-il dans mon panier ?',
      ar: 'شنوّة فما في السلة؟',
    },
    {
      en: 'Show me a gift idea for a team event',
      fr: 'Montre-moi une idée de cadeau pour un événement d’équipe',
      ar: 'ورّيني فكرة هدية لحفلة الفريق',
    },
    {
      en: 'Does any price wait for my answer?',
      fr: 'Un prix attend-il ma réponse ?',
      ar: 'فما سوم لازمني نجاوب عليه؟',
    },
    {
      en: 'Find handmade baskets for 50 guests',
      fr: 'Trouve des paniers faits main pour 50 invités',
      ar: 'لوّجلي قفف مصنوعة باليد لـ 50 ضيف',
    },
    {
      en: 'Send my cart as an order',
      fr: 'Envoie mon panier en commande',
      ar: 'ابعث السلة كطلبية',
    },
  ],
  artisane: [
    {
      en: 'Accept my new orders',
      fr: 'Accepte mes nouvelles commandes',
      ar: 'اقبللي الكوموندات الجدد',
    },
    {
      en: 'What do I have to finish this week?',
      fr: 'Que dois-je finir cette semaine ?',
      ar: 'شنوّة لازم نكمّل الجمعة هاذي؟',
    },
    {
      en: 'I finished my order',
      fr: 'J’ai fini ma commande',
      ar: 'كمّلت الكوموند متاعي',
    },
    {
      en: 'How much do I still have to be paid?',
      fr: 'Combien on me doit encore ?',
      ar: 'قدّاش باقيلي ما خلصتش؟',
    },
    {
      en: 'I have a problem, help me',
      fr: 'J’ai un problème, aide-moi',
      ar: 'عندي مشكلة، عاوني',
    },
  ],
  association: [
    {
      en: 'What is waiting for me?',
      fr: 'Qu’est-ce qui m’attend ?',
      ar: 'شنوّة الخدمة اللي تستنى فيّا؟',
    },
    {
      en: 'Are there new requests to accept?',
      fr: 'Y a-t-il de nouvelles demandes à accepter ?',
      ar: 'فما طلبات جديدة لازم نقبلها؟',
    },
    {
      en: 'How much do we owe our artisanes?',
      fr: 'Combien devons-nous à nos artisanes ?',
      ar: 'قدّاش لازم نخلّصو الحرفيات؟',
    },
    {
      en: 'Which of my products were refused?',
      fr: 'Lesquels de mes produits ont été refusés ?',
      ar: 'أما منتوجات متاعي ترفضت؟',
    },
  ],
  operator: [
    {
      en: 'Who is waiting for approval?',
      fr: 'Qui attend une validation ?',
      ar: 'شكون يستنى في الموافقة؟',
    },
    {
      en: 'What do I have to do today?',
      fr: 'Que dois-je faire aujourd’hui ?',
      ar: 'شنوّة عندي نعمل اليوم؟',
    },
  ],
  coordinator: [
    {
      en: 'Which requests are waiting for me?',
      fr: 'Quelles demandes m’attendent ?',
      ar: 'أما طلبات تستنى فيّا؟',
    },
    {
      en: 'Which orders are on their way?',
      fr: 'Quelles commandes sont en route ?',
      ar: 'أما طلبيات في الثنية؟',
    },
  ],
  finance: [
    {
      en: 'Which payments do I have to check?',
      fr: 'Quels paiements dois-je vérifier ?',
      ar: 'أما خلاصات لازم نثبّت فيها؟',
    },
    {
      en: 'Which products wait for a price check?',
      fr: 'Quels produits attendent une vérification de prix ?',
      ar: 'أما منتوجات تستنى مراجعة السوم؟',
    },
  ],
};

/** A few different suggestions each time: shuffled from the topics and the starters. */
export function nasoujSuggestions(role: NasoujRole, count = 3): Localized[] {
  const pool = [...nasoujTopics[role].map((topic) => topic.question), ...nasoujStarters[role]];
  for (let i = pool.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [pool[i], pool[j]] = [pool[j] as Localized, pool[i] as Localized];
  }
  return pool.slice(0, count);
}

export function nasoujReply(role: NasoujRole, locale: NasoujLocale, message: string) {
  const text = message.trim().toLowerCase();
  const topic = nasoujTopics[role].find(
    (item) =>
      item.question[locale].toLowerCase() === text ||
      item.keywords.some((keyword) => text.includes(keyword)),
  );
  return topic ? topic.answer[locale] : nasoujCopy.fallback[locale];
}
