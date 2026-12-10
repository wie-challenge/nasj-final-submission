import type { Table } from './types';

// The marketplace pages: catalog, cart, custom requests, products, artisanes, NASJ reviews,
// team, the welcome page and the artisane's own page.
export const market: Table = {
  // Catalog and cart
  'Dhmad secure payment': ['Paiement sécurisé Dhmad', 'الدفع الآمن عبر Dhmad'],
  'Bank transfer': ['Virement bancaire', 'تحويل بنكي'],
  'Minimum {count} · Ready in about {days} days': [
    'Minimum {count} · Prête en {days} jours environ',
    'الحد الأدنى {count} · جاهزة خلال {days} يومًا تقريبًا',
  ],
  'Quantity of {name}': ['Quantité de {name}', 'كمية {name}'],
  'Could not add this item.': ['Impossible d’ajouter cet article.', 'تعذّرت إضافة هذا المنتج.'],
  'Added ✓': ['Ajouté ✓', 'أُضيف ✓'],
  'Adding…': ['Ajout…', 'جارٍ الإضافة…'],
  'Add to cart': ['Ajouter au panier', 'إضافة إلى السلة'],
  'Handmade gifts, made by women artisans.': [
    'Des cadeaux faits main, par des artisanes.',
    'هدايا مصنوعة يدويًا بأيدي الحرفيات.',
  ],
  'Search products': ['Rechercher des produits', 'البحث عن منتجات'],
  'Request something custom': ['Demander une création sur mesure', 'طلب منتج خاص'],
  'All crafts': ['Tous les savoir-faire', 'كل الحرف'],
  'No products match your search.': [
    'Aucun produit ne correspond à votre recherche.',
    'لا توجد منتجات تطابق بحثك.',
  ],
  'Request it as a custom order': ['Demandez-le sur mesure', 'اطلبه كطلب خاص'],
  'Legal company name': ['Raison sociale', 'الاسم القانوني للشركة'],
  'Tax ID': ['Matricule fiscal', 'المعرّف الجبائي'],
  'Tax ID {id}': ['Matricule fiscal {id}', 'المعرّف الجبائي {id}'],
  'Billing address': ['Adresse de facturation', 'عنوان الفوترة'],
  'Shipping address': ['Adresse de livraison', 'عنوان التسليم'],
  'Person receiving the delivery': ['Personne qui réceptionne', 'الشخص الذي يستلم الطلبية'],
  'Payment method': ['Mode de paiement', 'طريقة الدفع'],
  'Add billing and delivery details': [
    'Ajouter les informations de facturation et de livraison',
    'إضافة معلومات الفوترة والتسليم',
  ],
  'Billing and delivery details': [
    'Informations de facturation et de livraison',
    'معلومات الفوترة والتسليم',
  ],
  'These details appear on your invoices and tell us where to deliver.': [
    'Ces informations figurent sur vos factures et nous indiquent où livrer.',
    'تظهر هذه المعلومات في فواتيرك وتخبرنا أين نسلّم.',
  ],
  'Save details': ['Enregistrer les informations', 'حفظ المعلومات'],
  'Details saved.': ['Informations enregistrées.', 'حُفظت المعلومات.'],
  'Could not update your cart.': ['Impossible de mettre à jour votre panier.', 'تعذّر تحديث سلتك.'],
  'Your cart': ['Votre panier', 'سلتك'],
  'Check your items and details, then send your request.': [
    'Vérifiez vos articles et vos informations, puis envoyez votre demande.',
    'تحقّق من منتجاتك ومعلوماتك، ثم أرسل طلبك.',
  ],
  '{price} each · minimum {count}': [
    '{price} l’unité · minimum {count}',
    '{price} للقطعة · الحد الأدنى {count}',
  ],
  'Billing and delivery': ['Facturation et livraison', 'الفوترة والتسليم'],
  'Add these before you can get an invoice or send.': [
    'Ajoutez-les avant d’obtenir une facture ou d’envoyer.',
    'أضفها قبل الحصول على فاتورة أو الإرسال.',
  ],
  Summary: ['Récapitulatif', 'الملخّص'],
  'Your items will arrive in {count} separate deliveries.': [
    'Vos articles arriveront en {count} livraisons distinctes.',
    'ستصلك منتجاتك في {count} عمليات تسليم منفصلة.',
  ],
  'Download pro forma invoice (PDF)': [
    'Télécharger la facture pro forma (PDF)',
    'تنزيل الفاتورة الأولية (PDF)',
  ],
  'Send your request': ['Envoyer votre demande', 'أرسل طلبك'],
  'You can still cancel until your request is approved.': [
    'Vous pouvez encore annuler tant que votre demande n’est pas validée.',
    'يمكنك الإلغاء ما دام طلبك لم يُقبل بعد.',
  ],
  'Confirm and send': ['Confirmer et envoyer', 'تأكيد وإرسال'],
  'Your request was sent.': ['Votre demande a été envoyée.', 'أُرسل طلبك.'],
  'Needed by (optional)': ['Pour le (facultatif)', 'مطلوبة بتاريخ (اختياري)'],
  'Note for NASJ (optional)': ['Note pour NASJ (facultatif)', 'ملاحظة لـ NASJ (اختياري)'],
  // Custom request
  'Show us what you have in mind. NASJ will send you a price, and you decide before work starts.': [
    'Montrez-nous ce que vous imaginez. NASJ vous enverra un prix, et vous décidez avant le début du travail.',
    'أرنا ما تفكّر فيه. سترسل لك NASJ سعرًا، وتقرّر قبل بدء العمل.',
  ],
  'First, your billing and delivery details': [
    'D’abord, vos informations de facturation et de livraison',
    'أولًا، معلومات الفوترة والتسليم',
  ],
  'We need these before we can take a request.': [
    'Nous en avons besoin avant de prendre une demande.',
    'نحتاج إليها قبل استلام أي طلب.',
  ],
  'Send custom request': ['Envoyer la demande sur mesure', 'إرسال الطلب الخاص'],
  'Your custom request was sent.': ['Votre demande sur mesure a été envoyée.', 'أُرسل طلبك الخاص.'],
  'Add a photo of the product you have in mind.': [
    'Ajoutez une photo du produit que vous imaginez.',
    'أضف صورة للمنتج الذي تفكّر فيه.',
  ],
  'An approved company account is required.': [
    'Un compte entreprise approuvé est requis.',
    'يلزم حساب شركة مقبول.',
  ],
  'What do you need?': ['De quoi avez-vous besoin ?', 'ماذا تحتاج؟'],
  'Describe it': ['Décrivez-le', 'صِفه'],
  'Size, colours, materials, your logo, the occasion…': [
    'Taille, couleurs, matières, votre logo, l’occasion…',
    'المقاس، الألوان، المواد، شعارك، المناسبة…',
  ],
  'Gift idea drawn by Nasouj': ['Idée cadeau dessinée par Nasouj', 'فكرة هدية رسمها نسوج'],
  'Nasouj’s gift idea: an AI concept image, not a product photo. It will be sent as your photo unless you choose another one below.':
    [
      'L’idée cadeau de Nasouj : une image conceptuelle générée par IA, pas une photo de produit. Elle sera envoyée comme votre photo, sauf si vous en choisissez une autre ci-dessous.',
      'فكرة هدية من نسوج: صورة تصوّرية مولَّدة بالذكاء الاصطناعي وليست صورة منتج. ستُرسل كصورتك ما لم تختر صورة أخرى أدناه.',
    ],
  'Another photo (optional)': ['Une autre photo (facultatif)', 'صورة أخرى (اختياري)'],
  'Photo of the product': ['Photo du produit', 'صورة المنتج'],
  // Association: products
  'This sheet is missing: {columns}.': [
    'Il manque dans ce fichier : {columns}.',
    'ينقص هذا الجدول: {columns}.',
  ],
  'This sheet has no products in it.': [
    'Ce fichier ne contient aucun produit.',
    'لا يحتوي هذا الجدول على أي منتج.',
  ],
  'Waiting for NASJ finance': ['En attente de la finance NASJ', 'في انتظار قسم المالية في NASJ'],
  'In the catalog': ['Au catalogue', 'في الكتالوج'],
  'Needs changes': ['À modifier', 'يحتاج إلى تعديل'],
  Removed: ['Retiré', 'مُزال'],
  'Product name': ['Nom du produit', 'اسم المنتج'],
  'Upload a photo, or paste a public link below. Without either we use a default picture.': [
    'Téléversez une photo ou collez un lien public ci-dessous. Sinon, nous utilisons une image par défaut.',
    'ارفع صورة أو الصق رابطًا عامًا أدناه. وإلا فسنستخدم صورة افتراضية.',
  ],
  'Or a public photo link': ['Ou un lien public vers une photo', 'أو رابط عام لصورة'],
  'Price per piece, excl. tax (TND)': [
    'Prix unitaire HT (TND)',
    'سعر القطعة دون احتساب الأداءات (د.ت)',
  ],
  "Artisanes' pay per piece (TND)": [
    'Rémunération des artisanes par pièce (TND)',
    'أجر الحرفيات للقطعة (د.ت)',
  ],
  'Days to make an order': ['Jours pour réaliser une commande', 'عدد أيام إنجاز الطلبية'],
  'Minimum quantity': ['Quantité minimale', 'الحد الأدنى للكمية'],
  'Upload a sheet': ['Importer un fichier', 'رفع جدول'],
  'Use an Excel (.xlsx) or CSV file. Add a public photo link for each product, or we use a default picture.':
    [
      'Utilisez un fichier Excel (.xlsx) ou CSV. Ajoutez un lien public de photo pour chaque produit, sinon nous utilisons une image par défaut.',
      'استخدم ملف Excel (.xlsx) أو CSV. أضف رابطًا عامًا لصورة كل منتج، وإلا فسنستخدم صورة افتراضية.',
    ],
  'Download the template': ['Télécharger le modèle', 'تنزيل النموذج'],
  'Your sheet': ['Votre fichier', 'جدولك'],
  'This sheet could not be read.': ['Ce fichier n’a pas pu être lu.', 'تعذّرت قراءة هذا الجدول.'],
  'Imported. NASJ finance will review the prices.': [
    'Importé. La finance de NASJ vérifiera les prix.',
    'تم الاستيراد. سيراجع قسم المالية في NASJ الأسعار.',
  ],
  'and {count} more': ['et {count} de plus', 'و{count} أخرى'],
  "Everything your association can make. NASJ finance checks each price and the artisanes' pay before it appears in the catalog.":
    [
      'Tout ce que votre association peut réaliser. La finance de NASJ vérifie chaque prix et la rémunération des artisanes avant leur publication au catalogue.',
      'كل ما تستطيع جمعيتك صنعه. يراجع قسم المالية في NASJ كل سعر وأجور الحرفيات قبل ظهوره في الكتالوج.',
    ],
  'Add product': ['Ajouter un produit', 'إضافة منتج'],
  'Add a product': ['Ajouter un produit', 'إضافة منتج'],
  'Added. NASJ finance will review the price.': [
    'Ajouté. La finance de NASJ vérifiera le prix.',
    'تمت الإضافة. سيراجع قسم المالية في NASJ السعر.',
  ],
  'You have no products yet. Add your first one above.': [
    'Vous n’avez pas encore de produit. Ajoutez le premier ci-dessus.',
    'ليست لديك منتجات بعد. أضف أول منتج أعلاه.',
  ],
  "Artisanes' pay": ['Rémunération des artisanes', 'أجور الحرفيات'],
  'Your changes go back to NASJ finance before they appear in the catalog.': [
    'Vos modifications repassent par la finance de NASJ avant d’apparaître au catalogue.',
    'تعود تعديلاتك إلى قسم المالية في NASJ قبل ظهورها في الكتالوج.',
  ],
  'Saved. NASJ finance will review it.': [
    'Enregistré. La finance de NASJ le vérifiera.',
    'تم الحفظ. سيراجعه قسم المالية في NASJ.',
  ],
  'It leaves the catalog. Past orders keep their records.': [
    'Il quitte le catalogue. Les commandes passées gardent leur historique.',
    'سيُزال من الكتالوج. تحتفظ الطلبيات السابقة بسجلاتها.',
  ],
  'Remove product': ['Retirer le produit', 'إزالة المنتج'],
  'Product removed.': ['Produit retiré.', 'أُزيل المنتج.'],
  // Association: artisanes
  'Full name': ['Nom complet', 'الاسم الكامل'],
  'ID number': ['Numéro de CIN', 'رقم بطاقة التعريف'],
  'What can she make?': ['Que sait-elle faire ?', 'ماذا تستطيع أن تصنع؟'],
  'She agreed to work with us and to have these details recorded.': [
    'Elle a accepté de travailler avec nous et l’enregistrement de ces informations.',
    'وافقت على العمل معنا وعلى تسجيل هذه المعلومات.',
  ],
  'Invited · send again': ['Invitée · renvoyer', 'مدعوة · إعادة الإرسال'],
  'Give her a login': ['Lui créer un accès', 'منحها حسابًا'],
  'A login for {name}': ['Un accès pour {name}', 'حساب لـ {name}'],
  'She gets an email to create her account. She will see only the orders she works on and her pay, and can ask Nasouj about them in Derja.':
    [
      'Elle reçoit un e-mail pour créer son compte. Elle ne verra que les commandes sur lesquelles elle travaille et sa rémunération, et pourra interroger Nasouj en derja.',
      'تتلقّى رسالة لإنشاء حسابها. سترى فقط الطلبيات التي تعمل عليها وأجرها، ويمكنها سؤال نسوج عنها بالدارجة.',
    ],
  'Send the invitation': ['Envoyer l’invitation', 'إرسال الدعوة'],
  'Invitation sent.': ['Invitation envoyée.', 'أُرسلت الدعوة.'],
  "Her email (or a relative's)": [
    'Son e-mail (ou celui d’un proche)',
    'بريدها الإلكتروني (أو بريد أحد أقاربها)',
  ],
  'The women who work with your association, what each one can make, and what they are owed.': [
    'Les femmes qui travaillent avec votre association, ce que chacune sait faire et ce qui leur est dû.',
    'النساء اللواتي يعملن مع جمعيتك، وما تستطيع كل واحدة صنعه، والمستحقّ لهن.',
  ],
  'Add artisane': ['Ajouter une artisane', 'إضافة حرفية'],
  'Add an artisane': ['Ajouter une artisane', 'إضافة حرفية'],
  'Nobody yet. Add your first artisane above.': [
    'Personne pour l’instant. Ajoutez votre première artisane ci-dessus.',
    'لا أحد بعد. أضف أول حرفية أعلاه.',
  ],
  ID: ['CIN', 'بطاقة التعريف'],
  'Can make': ['Sait faire', 'تستطيع صنع'],
  'Active orders': ['Commandes en cours', 'الطلبيات الجارية'],
  Owed: ['Dû', 'المستحقّ'],
  'Her login': ['Son accès', 'حسابها'],
  // NASJ: organizations
  'Request changes': ['Demander des modifications', 'طلب تعديلات'],
  'Review organization registration and representative authority before granting workspace access.':
    [
      'Vérifiez l’immatriculation de l’organisation et le pouvoir du représentant avant d’ouvrir l’accès.',
      'راجع تسجيل المنظمة وصفة ممثّلها قبل منح الوصول.',
    ],
  'Waiting for review': ['En attente d’examen', 'في انتظار المراجعة'],
  'Changes requested': ['Modifications demandées', 'طُلبت تعديلات'],
  'Verification documents': ['Documents de vérification', 'وثائق التحقّق'],
  'Registration: {number}': ['Immatriculation : {number}', 'التسجيل: {number}'],
  'Registration PDF': ['PDF d’immatriculation', 'ملف التسجيل PDF'],
  'Registration PDF missing': ['PDF d’immatriculation manquant', 'ملف التسجيل PDF غير موجود'],
  'Authority PDF': ['PDF de pouvoir', 'ملف صفة التمثيل PDF'],
  'Authority PDF missing': ['PDF de pouvoir manquant', 'ملف صفة التمثيل PDF غير موجود'],
  'I checked that the registration PDF matches the organization name and registration number.': [
    'J’ai vérifié que le PDF d’immatriculation correspond au nom et au numéro de l’organisation.',
    'تحقّقت من أن ملف التسجيل يطابق اسم المنظمة ورقم تسجيلها.',
  ],
  'I checked that the named representative is authorized to act for this organization.': [
    'J’ai vérifié que le représentant désigné est habilité à agir pour cette organisation.',
    'تحقّقت من أن الممثّل المذكور مخوَّل بالتصرّف باسم هذه المنظمة.',
  ],
  'What should the applicant correct? (required when requesting changes)': [
    'Que doit corriger le demandeur ? (obligatoire pour demander des modifications)',
    'ما الذي يجب أن يصحّحه مقدّم الطلب؟ (إلزامي عند طلب تعديلات)',
  ],
  // NASJ: finance
  '{percent}% · below the {minimum}% minimum': [
    '{percent} % · sous le minimum de {minimum} %',
    '{percent}% · أقل من الحد الأدنى {minimum}%',
  ],
  'Orders and invoices': ['Commandes et factures', 'الطلبيات والفواتير'],
  'Artisanes’ payments': ['Paiements des artisanes', 'مدفوعات الحرفيات'],
  'Check that every price is fair, that the artisanes are paid properly and that every invoice is right.':
    [
      'Vérifiez que chaque prix est juste, que les artisanes sont correctement payées et que chaque facture est exacte.',
      'تحقّق من أن كل سعر عادل، وأن الحرفيات يتقاضين أجرهن كما يجب، وأن كل فاتورة صحيحة.',
    ],
  'Their share': ['Leur part', 'نصيبهن'],
  'Price {price}, artisanes’ pay {pay}.': [
    'Prix {price}, rémunération des artisanes {pay}.',
    'السعر {price}، أجور الحرفيات {pay}.',
  ],
  'Note (required to reject)': ['Note (obligatoire pour refuser)', 'ملاحظة (إلزامية للرفض)'],
  'Payments are not collected yet.': [
    'Les paiements ne sont pas encore encaissés.',
    'لا تُحصَّل المدفوعات بعد.',
  ],
  'No priced orders yet.': [
    'Aucune commande chiffrée pour l’instant.',
    'لا توجد طلبيات مسعّرة بعد.',
  ],
  'Check the invoice for {code}?': ['Vérifier la facture de {code} ?', 'التحقّق من فاتورة {code}؟'],
  'Total {amount}.': ['Total {amount}.', 'المجموع {amount}.'],
  'No artisanes assigned yet.': ['Aucune artisane affectée pour l’instant.', 'لم تُعيَّن حرفيات بعد.'],
  'Check payment': ['Vérifier le paiement', 'التحقّق من الدفع'],
  'Check this payment?': ['Vérifier ce paiement ?', 'التحقّق من هذه الدفعة؟'],
  'The association recorded {amount} paid to {name}.': [
    'L’association a enregistré {amount} payés à {name}.',
    'سجّلت الجمعية دفع {amount} إلى {name}.',
  ],
  'Payment checked.': ['Paiement vérifié.', 'تم التحقّق من الدفعة.'],
  // Team
  'The people who can act for your organization. Each person belongs to one organization.': [
    'Les personnes qui peuvent agir pour votre organisation. Chaque personne appartient à une seule organisation.',
    'الأشخاص الذين يمكنهم التصرّف باسم منظمتك. ينتمي كل شخص إلى منظمة واحدة.',
  ],
  'Invite someone': ['Inviter quelqu’un', 'دعوة شخص'],
  'Invite someone to your team': ['Inviter quelqu’un dans votre équipe', 'دعوة شخص إلى فريقك'],
  'We will email them an invitation.': [
    'Nous lui enverrons une invitation par e-mail.',
    'سنرسل إليه دعوة بالبريد الإلكتروني.',
  ],
  'Send invitation': ['Envoyer l’invitation', 'إرسال الدعوة'],
  'Their email address': ['Son adresse e-mail', 'بريده الإلكتروني'],
  Access: ['Accès', 'الصلاحية'],
  Manager: ['Responsable', 'مسؤول'],
  Member: ['Membre', 'عضو'],
  'Waiting until {date}': ['En attente jusqu’au {date}', 'في الانتظار حتى {date}'],
  'You are not part of a company or association yet.': [
    'Vous ne faites pas encore partie d’une entreprise ou d’une association.',
    'لست عضوًا في شركة أو جمعية بعد.',
  ],
  // Welcome
  'Legal organization name': ['Nom légal de l’organisation', 'الاسم القانوني للمنظمة'],
  'Company registration number': ['Numéro d’immatriculation de l’entreprise', 'رقم تسجيل الشركة'],
  'Association registration reference': [
    'Référence d’enregistrement de l’association',
    'مرجع تسجيل الجمعية',
  ],
  'Representative’s full name': ['Nom complet du représentant', 'الاسم الكامل للممثّل'],
  'Contact email': ['E-mail de contact', 'بريد التواصل'],
  'What does the organization do? (at least 10 characters)': [
    'Que fait l’organisation ? (au moins 10 caractères)',
    'ما نشاط المنظمة؟ (10 أحرف على الأقل)',
  ],
  'Saved PDF:': ['PDF enregistré :', 'ملف PDF المحفوظ:'],
  'Replace PDF': ['Remplacer le PDF', 'استبدال ملف PDF'],
  'Save PDF': ['Enregistrer le PDF', 'حفظ ملف PDF'],
  'PDF saved.': ['PDF enregistré.', 'حُفظ ملف PDF.'],
  'Choose a PDF to upload.': ['Choisissez un PDF à téléverser.', 'اختر ملف PDF لرفعه.'],
  'Your draft is saved. Verify your account to continue with your organization documents.': [
    'Votre brouillon est enregistré. Vérifiez votre compte pour continuer avec les documents de l’organisation.',
    'حُفظت مسودتك. أكّد حسابك لمتابعة وثائق منظمتك.',
  ],
  'NASJ requested changes:': ['NASJ a demandé des modifications :', 'طلبت NASJ تعديلات:'],
  'Review your details and documents, then resubmit.': [
    'Vérifiez vos informations et documents, puis renvoyez.',
    'راجع معلوماتك ووثائقك، ثم أعد الإرسال.',
  ],
  'Organization details': ['Informations de l’organisation', 'معلومات المنظمة'],
  '1. Organization details': ['1. Informations de l’organisation', '1. معلومات المنظمة'],
  'Representative: {name}': ['Représentant·e : {name}', 'الممثّل: {name}'],
  '2. Verification documents': ['2. Documents de vérification', '2. وثائق التحقّق'],
  'NASJ reviewers use these documents to check your application. Please leave out personal ID numbers and bank details.':
    [
      'Les équipes de NASJ utilisent ces documents pour vérifier votre demande. N’y mettez ni numéro d’identité personnel ni coordonnées bancaires.',
      'يستخدم مراجعو NASJ هذه الوثائق للتحقّق من طلبك. يُرجى عدم تضمين أرقام الهوية الشخصية أو المعلومات البنكية.',
    ],
  'Organization registration': ['Immatriculation de l’organisation', 'تسجيل المنظمة'],
  'Provide a registration certificate or registry extract showing the legal name and registration reference.':
    [
      'Fournissez un certificat d’immatriculation ou un extrait du registre indiquant le nom légal et la référence d’enregistrement.',
      'قدّم شهادة تسجيل أو مضمونًا من السجل يبيّن الاسم القانوني ومرجع التسجيل.',
    ],
  'Representative authority': ['Pouvoir de représentation', 'صفة التمثيل'],
  'Provide a signed mandate, appointment letter, or registry extract showing that you may act for the organization.':
    [
      'Fournissez un mandat signé, une lettre de nomination ou un extrait du registre montrant que vous pouvez agir pour l’organisation.',
      'قدّم تفويضًا موقَّعًا أو رسالة تعيين أو مضمونًا من السجل يثبت أنك مخوَّل بالتصرّف باسم المنظمة.',
    ],
  '3. Send for review': ['3. Envoyer pour examen', '3. الإرسال للمراجعة'],
  'Resubmit application': ['Renvoyer la demande', 'إعادة إرسال الطلب'],
  'Send application': ['Envoyer la demande', 'إرسال الطلب'],
  'Save the registration number and both PDFs to submit.': [
    'Enregistrez le numéro d’immatriculation et les deux PDF pour envoyer.',
    'احفظ رقم التسجيل وملفّي PDF للإرسال.',
  ],
  'Nasouj, the NASJ assistant, waving': [
    'Nasouj, l’assistant de NASJ, qui salue',
    'نسوج، مساعد NASJ، يلوّح بيده',
  ],
  'Welcome to NASJ': ['Bienvenue sur NASJ', 'مرحبًا بك في NASJ'],
  'Who are you joining us as?': ['À quel titre nous rejoignez-vous ?', 'بأيّ صفة تنضمّ إلينا؟'],
  'Create a company': ['Créer une entreprise', 'إنشاء شركة'],
  'Order handmade gifts and products': [
    'Commandez des cadeaux et produits faits main',
    'اطلب هدايا ومنتجات مصنوعة يدويًا',
  ],
  'Create an association': ['Créer une association', 'إنشاء جمعية'],
  'Offer the crafts of the artisanes you work with': [
    'Proposez le savoir-faire des artisanes avec qui vous travaillez',
    'اعرض حرف الحرفيات اللواتي تعمل معهن',
  ],
  'Finish your application': ['Terminez votre demande', 'أكمل طلبك'],
  'Update your application': ['Mettez à jour votre demande', 'حدّث طلبك'],
  'Your application is in review': ['Votre demande est en cours d’examen', 'طلبك قيد المراجعة'],
  'NASJ is reviewing {name}. Check back here for the decision or any requested changes.': [
    'NASJ examine {name}. Revenez ici pour connaître la décision ou les modifications demandées.',
    'تراجع NASJ {name}. عد إلى هنا لمعرفة القرار أو أي تعديلات مطلوبة.',
  ],
  '{name} is approved': ['{name} est approuvée', 'تمت الموافقة على {name}'],
  'Open your workspace': ['Ouvrir votre espace', 'افتح مساحة عملك'],
  '{name} is suspended': ['{name} est suspendue', 'عُلّق حساب {name}'],
  'Please contact the NASJ team.': ['Contactez l’équipe NASJ.', 'يُرجى التواصل مع فريق NASJ.'],
  'Register your association': ['Inscrivez votre association', 'سجّل جمعيتك'],
  'Register your company': ['Inscrivez votre entreprise', 'سجّل شركتك'],
  'Save your organization details first. Add your verification documents when the draft is ready.':
    [
      'Enregistrez d’abord les informations de l’organisation. Ajoutez les documents une fois le brouillon prêt.',
      'احفظ معلومات منظمتك أولًا. أضف وثائق التحقّق عندما تكون المسودة جاهزة.',
    ],
  'Save and continue': ['Enregistrer et continuer', 'حفظ ومتابعة'],
  'Application draft saved.': ['Brouillon de demande enregistré.', 'حُفظت مسودة الطلب.'],
  'We couldn’t confirm that your draft was saved. Your details are still here. Choose Save and continue to retry.':
    [
      'Nous n’avons pas pu confirmer l’enregistrement de votre brouillon. Vos informations sont toujours là. Choisissez « Enregistrer et continuer » pour réessayer.',
      'تعذّر التأكّد من حفظ مسودتك. معلوماتك ما زالت هنا. اختر «حفظ ومتابعة» لإعادة المحاولة.',
    ],
  // The artisane's own page
  'Waiting for approval': ['En attente de validation', 'في انتظار الموافقة'],
  'Work in progress': ['Travail en cours', 'العمل جارٍ'],
  'Handed to NASJ': ['Remise à NASJ', 'سُلّمت إلى NASJ'],
  'On its way to the company': ['En route vers l’entreprise', 'في الطريق إلى الشركة'],
  'The orders you work on and your pay.': [
    'Les commandes sur lesquelles vous travaillez et votre rémunération.',
    'الطلبيات التي تعملين عليها وأجرك.',
  ],
  'Hello {name}': ['Bonjour {name}', 'مرحبًا {name}'],
  'You have no work right now. Your association will tell you when there is.': [
    'Vous n’avez pas de travail pour le moment. Votre association vous préviendra.',
    'ليس لديك عمل حاليًا. ستخبرك جمعيتك عندما يتوفّر.',
  ],
  'Finish by': ['À terminer avant le', 'الإنهاء قبل'],
  'Your pay': ['Votre rémunération', 'أجرك'],
  // Catalog sort, cart and order list helpers (8 Dec 2026)
  '{name} is in your cart.': ['{name} est dans votre panier.', '{name} في سلتك.'],
  'View cart': ['Voir le panier', 'عرض السلة'],
  Suggested: ['Suggestion', 'المقترح'],
  'Price: low to high': ['Prix croissant', 'السعر: من الأقل إلى الأعلى'],
  'Price: high to low': ['Prix décroissant', 'السعر: من الأعلى إلى الأقل'],
  'Name: A to Z': ['Nom : A à Z', 'الاسم: أبجديًا'],
  '1 product': ['1 produit', 'منتج واحد'],
  '{count} products': ['{count} produits', '{count} منتجات'],
  'Sort by': ['Trier par', 'ترتيب حسب'],
  '{name} was removed from your cart.': [
    '{name} a été retiré de votre panier.',
    'أُزيل {name} من سلتك.',
  ],
  Undo: ['Annuler', 'تراجع'],
  'One less': ['Un de moins', 'واحد أقل'],
  'One more': ['Un de plus', 'واحد أكثر'],
  'The minimum for {name} is {count}.': [
    'Le minimum pour {name} est de {count}.',
    'الحد الأدنى لـ {name} هو {count}.',
  ],
  'No orders in progress right now.': [
    'Aucune commande en cours pour le moment.',
    'لا توجد طلبات قيد التنفيذ حاليًا.',
  ],
  'No finished orders yet.': [
    'Aucune commande terminée pour le moment.',
    'لا توجد طلبات منتهية بعد.',
  ],
  'Orders can be cancelled only until they are approved.': [
    'Une commande ne peut être annulée qu’avant son approbation.',
    'لا يمكن إلغاء الطلب إلا قبل الموافقة عليه.',
  ],
  'Contact support': ['Contacter l’assistance', 'تواصل مع الدعم'],
};
