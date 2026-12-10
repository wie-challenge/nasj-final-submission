import type { Table } from './types';

// The artisane's own pages (My work, My health, Help from NASJ) and the association's view of
// the women's wellbeing. Short, everyday words; Arabic is formal and speaks to a woman.
export const women: Table = {
  // My work
  'New work': ['Nouveau travail', 'عمل جديد'],
  'To do': ['À faire', 'للإنجاز'],
  Done: ['Terminé', 'منجَز'],
  Today: ['Aujourd’hui', 'اليوم'],
  Tomorrow: ['Demain', 'غدًا'],
  '{count} days left': ['Encore {count} jours', 'بقي {count} أيام'],
  '{count} days late': ['{count} jours de retard', 'تأخّر {count} أيام'],
  'I can’t': ['Je ne peux pas', 'لا أستطيع'],
  'I finished': ['J’ai fini', 'أنهيتُ العمل'],
  'Yes, it is finished': ['Oui, c’est fini', 'نعم، انتهى'],
  'Why?': ['Pourquoi ?', 'لماذا؟'],
  'No time': ['Pas le temps', 'لا وقت لديّ'],
  'I am sick': ['Je suis malade', 'أنا مريضة'],
  'Other reason': ['Autre raison', 'سبب آخر'],
  'You said no': ['Vous avez refusé', 'اعتذرتِ'],
  'Accept a new order to start.': [
    'Acceptez une nouvelle commande pour commencer.',
    'اقبلي طلبًا جديدًا للبدء.',
  ],
  'Nothing to do right now.': ['Rien à faire pour le moment.', 'لا شيء للإنجاز الآن.'],
  'My calendar': ['Mon calendrier', 'تقويمي'],
  'Previous month': ['Mois précédent', 'الشهر السابق'],
  'Next month': ['Mois suivant', 'الشهر التالي'],
  'Something went wrong.': ['Un problème est survenu.', 'حدث خطأ ما.'],

  // My health
  'My health': ['Ma santé', 'صحتي'],
  'You are fine': ['Vous allez bien', 'أنتِ بخير'],
  'Everything looks normal.': ['Tout semble normal.', 'كل شيء يبدو طبيعيًا.'],
  'Take a rest': ['Reposez-vous', 'خذي قسطًا من الراحة'],
  'Drink water and rest a little.': [
    'Buvez de l’eau et reposez-vous un peu.',
    'اشربي الماء واستريحي قليلًا.',
  ],
  'Help is coming': ['L’aide arrive', 'المساعدة قادمة'],
  'Your association has been told.': ['Votre association est prévenue.', 'تم إعلام جمعيتكِ.'],
  'Heart (beats a minute)': ['Cœur (battements par minute)', 'القلب (نبضة في الدقيقة)'],
  'Blood pressure': ['Tension', 'ضغط الدم'],
  Oxygen: ['Oxygène', 'الأكسجين'],
  Temperature: ['Température', 'الحرارة'],
  'My week': ['Ma semaine', 'أسبوعي'],
  'Bracelet connected': ['Bracelet connecté', 'السوار متصل'],
  'Bracelet not connected': ['Bracelet non connecté', 'السوار غير متصل'],
  'Updated at {time}': ['Mis à jour à {time}', 'آخر تحديث {time}'],

  // Help from NASJ
  'What is it about?': ['C’est à propos de quoi ?', 'ما الموضوع؟'],
  'My money': ['Mon argent', 'مالي'],
  'An order': ['Une commande', 'طلب'],
  'Something else': ['Autre chose', 'شيء آخر'],
  'Tell us in a few words': ['Dites-le en quelques mots', 'أخبرينا بكلمات قليلة'],
  'Write a little more, please.': [
    'Écrivez un peu plus, s’il vous plaît.',
    'اكتبي أكثر قليلًا من فضلك.',
  ],
  Sent: ['Envoyé', 'أُرسل'],
  'NASJ will answer you soon.': ['NASJ vous répondra bientôt.', 'سترد عليكِ NASJ قريبًا.'],
  'My requests': ['Mes demandes', 'طلباتي'],
  'NASJ is on it': ['NASJ s’en occupe', 'NASJ تهتم بالأمر'],
  Answered: ['Répondu', 'تم الرد'],

  // Association: the order page
  'Their deadline': ['Leur date limite', 'موعدهنّ النهائي'],
  'Ready for the company on': ['Prête pour l’entreprise le', 'جاهزة للشركة يوم'],
  'Her answer': ['Sa réponse', 'ردّها'],
  Deadline: ['Date limite', 'الموعد النهائي'],
  'Can’t do it': ['Ne peut pas', 'لا تستطيع'],
  'Waiting for her': ['En attente de sa réponse', 'بانتظار ردّها'],
  Sick: ['Malade', 'مريضة'],

  // Association: the women's wellbeing
  'Women’s wellbeing': ['Bien-être des femmes', 'صحة النساء'],
  'Only how they are, from their bracelet. Never their health details.': [
    'Seulement leur état, depuis leur bracelet. Jamais leurs données de santé.',
    'حالتهنّ فقط من السوار، دون أي تفاصيل صحية.',
  ],
  Fine: ['Bien', 'بخير'],
  'Not ok': ['Pas bien', 'ليست بخير'],
  'In danger': ['En danger', 'في خطر'],
  'No bracelet': ['Pas de bracelet', 'بلا سوار'],
  'No artisanes yet.': ['Aucune artisane pour le moment.', 'لا توجد حرفيات بعد.'],
  '{name} may be in danger': ['{name} est peut-être en danger', 'قد تكون {name} في خطر'],
  '{count} artisanes may be in danger': [
    '{count} artisanes sont peut-être en danger',
    'قد تكون {count} حرفيات في خطر',
  ],
  'Since {time}. Call for help now.': [
    'Depuis {time}. Appelez les secours maintenant.',
    'منذ {time}. اتصلوا بالنجدة الآن.',
  ],
  Ambulance: ['SAMU', 'الإسعاف'],
  'Civil protection': ['Protection civile', 'الحماية المدنية'],
  Police: ['Police', 'الشرطة'],
  'Where she is': ['Où elle est', 'مكانها'],
  'I’m on it': ['Je m’en occupe', 'سأهتم بالأمر'],
  'Someone is on it': ['Quelqu’un s’en occupe', 'هناك من يهتم بالأمر'],
  'See now': ['Voir maintenant', 'عرض الآن'],

  // Notifications (the part before the name or the order)
  'New work for you': ['Nouveau travail pour vous', 'عمل جديد لكِ'],
  'An artisane accepted': ['Une artisane a accepté', 'قبلت حرفية العمل'],
  'An artisane can’t do it': ['Une artisane ne peut pas le faire', 'اعتذرت حرفية عن العمل'],
  'An artisane finished her part': ['Une artisane a fini sa part', 'أنهت حرفية عملها'],
  'All artisanes finished': ['Toutes les artisanes ont fini', 'أنهت كل الحرفيات العمل'],
  'An artisane may be in danger': [
    'Une artisane est peut-être en danger',
    'قد تكون إحدى الحرفيات في خطر',
  ],

  // Errors from the API
  'Your bracelet has not sent anything yet.': [
    'Votre bracelet n’a encore rien envoyé.',
    'لم يرسل سواركِ أي شيء بعد.',
  ],
  'Choose a deadline from today on.': [
    'Choisissez une date à partir d’aujourd’hui.',
    'اختاروا موعدًا ابتداءً من اليوم.',
  ],
  'The deadline must be before the company’s date.': [
    'La date limite doit être avant la date de l’entreprise.',
    'يجب أن يكون الموعد قبل تاريخ الشركة.',
  ],
  "Choose the artisanes' deadline: the company's date is too close.": [
    'Choisissez la date limite des artisanes : la date de l’entreprise est trop proche.',
    'اختاروا موعد الحرفيات: تاريخ الشركة قريب جدًا.',
  ],
  'You already answered this order.': [
    'Vous avez déjà répondu à cette commande.',
    'سبق أن أجبتِ على هذا الطلب.',
  ],
  'This order has moved on.': ['Cette commande a avancé.', 'تقدّم هذا الطلب إلى مرحلة أخرى.'],
  'Accept the order first, or it is already finished.': [
    'Acceptez d’abord la commande, ou elle est déjà finie.',
    'اقبلي الطلب أولًا، أو أنه انتهى بالفعل.',
  ],
  'This alert is closed or already handled.': [
    'Cette alerte est fermée ou déjà prise en charge.',
    'هذا التنبيه مغلق أو تمت معالجته.',
  ],
};
