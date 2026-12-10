import type { Table } from './types';

// Profile, security, privacy, help requests, activity history, admin users, invitations, the
// public package page and the order payment panel.
export const account: Table = {
  // Profile
  'Unable to load sessions.': ['Impossible de charger les sessions.', 'تعذّر تحميل الجلسات.'],
  'Your profile has been saved.': ['Votre profil a été enregistré.', 'حُفظ ملفك الشخصي.'],
  'Password updated. Other sessions have been signed out.': [
    'Mot de passe modifié. Les autres sessions ont été déconnectées.',
    'تم تحديث كلمة المرور. سُجّل الخروج من الجلسات الأخرى.',
  ],
  'Your details, password and security, all in one place.': [
    'Vos informations, votre mot de passe et votre sécurité, au même endroit.',
    'معلوماتك وكلمة المرور والأمان، في مكان واحد.',
  ],
  'Your organization': ['Votre organisation', 'منظمتك'],
  'Manage your team': ['Gérer votre équipe', 'إدارة فريقك'],
  'Personal details': ['Informations personnelles', 'المعلومات الشخصية'],
  'Your name is how we’ll address you.': [
    'C’est le nom que nous utiliserons pour vous.',
    'هو الاسم الذي سنخاطبك به.',
  ],
  'Save profile': ['Enregistrer le profil', 'حفظ الملف الشخصي'],
  'Change email address': ['Changer d’adresse e-mail', 'تغيير البريد الإلكتروني'],
  'Confirm the change through your current email, then verify the new address. Your login email stays unchanged until verification completes. A recent sign-in is required.':
    [
      'Confirmez le changement depuis votre e-mail actuel, puis vérifiez la nouvelle adresse. Votre e-mail de connexion ne change qu’après vérification. Une connexion récente est requise.',
      'أكّد التغيير عبر بريدك الحالي، ثم أكّد العنوان الجديد. يبقى بريد الدخول كما هو حتى يكتمل التأكيد. يلزم تسجيل دخول حديث.',
    ],
  'Request email change': ['Demander le changement', 'طلب تغيير البريد'],
  'New email address': ['Nouvelle adresse e-mail', 'البريد الإلكتروني الجديد'],
  'A new password signs out your other devices.': [
    'Un nouveau mot de passe déconnecte vos autres appareils.',
    'تؤدّي كلمة المرور الجديدة إلى تسجيل خروج أجهزتك الأخرى.',
  ],
  'Current password': ['Mot de passe actuel', 'كلمة المرور الحالية'],
  'Signed-in devices': ['Appareils connectés', 'الأجهزة المتصلة'],
  'Sign out everywhere except on this device.': [
    'Se déconnecter partout sauf sur cet appareil.',
    'تسجيل الخروج من كل الأجهزة ما عدا هذا الجهاز.',
  ],
  'Sign out other devices': ['Déconnecter les autres appareils', 'تسجيل خروج الأجهزة الأخرى'],
  'Checking your devices…': ['Vérification de vos appareils…', 'جارٍ التحقّق من أجهزتك…'],
  'You are signed in on 1 device.': [
    'Vous êtes connecté sur 1 appareil.',
    'أنت متصل على جهاز واحد.',
  ],
  'You are signed in on {count} devices.': [
    'Vous êtes connecté sur {count} appareils.',
    'أنت متصل على {count} أجهزة.',
  ],
  'Deactivate account': ['Désactiver le compte', 'إلغاء تفعيل الحساب'],
  'Deactivation prevents sign-in and ends all your sessions. Your records are retained. Contact an administrator if you need to restore access.':
    [
      'La désactivation empêche la connexion et ferme toutes vos sessions. Vos données sont conservées. Contactez un administrateur pour rétablir l’accès.',
      'يمنع إلغاء التفعيل تسجيل الدخول وينهي كل جلساتك. تُحفظ سجلاتك. تواصل مع مسؤول إذا احتجت إلى استعادة الوصول.',
    ],
  'Assign another active manager before deactivating your account:': [
    'Désignez un autre responsable actif avant de désactiver votre compte :',
    'عيّن مسؤولًا نشطًا آخر قبل إلغاء تفعيل حسابك:',
  ],
  'Type DEACTIVATE to confirm': ['Tapez DEACTIVATE pour confirmer', 'اكتب DEACTIVATE للتأكيد'],
  'Deactivate my account': ['Désactiver mon compte', 'إلغاء تفعيل حسابي'],
  'Your data and privacy': ['Vos données et votre vie privée', 'بياناتك وخصوصيتك'],
  // Security
  'Authenticator setup QR code': [
    'Code QR de configuration de l’authentificateur',
    'رمز QR لإعداد تطبيق المصادقة',
  ],
  'Setup details were incomplete.': [
    'Les informations de configuration étaient incomplètes.',
    'كانت معلومات الإعداد ناقصة.',
  ],
  'Account security.': ['Sécurité du compte.', 'أمان الحساب.'],
  'Protect your account with an authenticator app and recovery codes.': [
    'Protégez votre compte avec une application d’authentification et des codes de récupération.',
    'احمِ حسابك بتطبيق مصادقة ورموز استعادة.',
  ],
  'Two-factor authentication': ['Double authentification', 'المصادقة الثنائية'],
  'Two-factor authentication is enabled.': [
    'La double authentification est activée.',
    'المصادقة الثنائية مفعّلة.',
  ],
  'Two-factor authentication is not enabled.': [
    'La double authentification n’est pas activée.',
    'المصادقة الثنائية غير مفعّلة.',
  ],
  'Two-factor authentication is required for privileged actions. Complete enrollment before managing organization access or administration.':
    [
      'La double authentification est requise pour les actions sensibles. Terminez l’activation avant de gérer les accès ou l’administration.',
      'المصادقة الثنائية مطلوبة للإجراءات الحسّاسة. أكمل التفعيل قبل إدارة صلاحيات المنظمة أو الإدارة.',
    ],
  'Set up authenticator': ['Configurer l’authentificateur', 'إعداد تطبيق المصادقة'],
  'Password for authenticator setup': [
    'Mot de passe pour la configuration',
    'كلمة المرور لإعداد تطبيق المصادقة',
  ],
  'Add to your authenticator': ['Ajouter à votre authentificateur', 'أضف إلى تطبيق المصادقة'],
  'Scan this code with your authenticator app, or import the setup URI. Keep both private.': [
    'Scannez ce code avec votre application, ou importez l’URI de configuration. Gardez-les privés.',
    'امسح هذا الرمز بتطبيق المصادقة، أو استورد رابط الإعداد. احتفظ بهما سرًّا.',
  ],
  'Authenticator setup URI': ['URI de configuration', 'رابط الإعداد'],
  'Save your recovery codes': ['Enregistrez vos codes de récupération', 'احفظ رموز الاستعادة'],
  'Store these codes somewhere private. Each code can be used once if you lose access to the authenticator.':
    [
      'Conservez ces codes en lieu sûr. Chaque code peut servir une fois si vous perdez l’accès à l’authentificateur.',
      'احفظ هذه الرموز في مكان آمن. يُستخدم كل رمز مرة واحدة إذا فقدت الوصول إلى تطبيق المصادقة.',
    ],
  'Confirm authenticator code': ['Confirmer le code', 'تأكيد رمز المصادقة'],
  'Six-digit authenticator code': ['Code à six chiffres', 'رمز المصادقة المكوّن من ستة أرقام'],
  'Verify this session': ['Vérifier cette session', 'تأكيد هذه الجلسة'],
  'Authenticator code for this session': [
    'Code d’authentification pour cette session',
    'رمز المصادقة لهذه الجلسة',
  ],
  'Your privileged access requires two-factor authentication to remain enabled.': [
    'Votre accès privilégié exige que la double authentification reste activée.',
    'تتطلّب صلاحياتك الخاصة إبقاء المصادقة الثنائية مفعّلة.',
  ],
  'Disable two-factor authentication': [
    'Désactiver la double authentification',
    'إيقاف المصادقة الثنائية',
  ],
  'Disable two-factor authentication? Privileged operations will require re-enrollment.': [
    'Désactiver la double authentification ? Les actions sensibles exigeront une nouvelle activation.',
    'إيقاف المصادقة الثنائية؟ ستتطلّب الإجراءات الحسّاسة إعادة التفعيل.',
  ],
  'Password to disable two-factor authentication': [
    'Mot de passe pour désactiver la double authentification',
    'كلمة المرور لإيقاف المصادقة الثنائية',
  ],
  'Continue application': ['Continuer la demande', 'متابعة الطلب'],
  'Sign in again': ['Reconnectez-vous', 'سجّل الدخول من جديد'],
  'to continue setting up two-factor authentication.': [
    'pour continuer la configuration de la double authentification.',
    'لمتابعة إعداد المصادقة الثنائية.',
  ],
  'QR code for the public traceability page': [
    'Code QR de la page publique de traçabilité',
    'رمز QR لصفحة التتبّع العامة',
  ],
  'Synthetic public QR. Scanning it opens the traceability page. It is not a carrier tracking code.':
    [
      'QR public de démonstration. Il ouvre la page de traçabilité. Ce n’est pas un code de suivi transporteur.',
      'رمز QR عام تجريبي. يفتح صفحة التتبّع. وليس رمز تتبّع لشركة الشحن.',
    ],
  // Privacy
  'Privacy request review.': ['Examen des demandes de confidentialité.', 'مراجعة طلبات الخصوصية.'],
  'Your data and privacy.': ['Vos données et votre vie privée.', 'بياناتك وخصوصيتك.'],
  'Review requests and record outcomes and any retention exceptions.': [
    'Examinez les demandes et enregistrez les décisions et les exceptions de conservation.',
    'راجع الطلبات وسجّل النتائج وأي استثناءات للحفظ.',
  ],
  'Request a correction, export or deletion and track its progress.': [
    'Demandez une correction, un export ou une suppression et suivez son avancement.',
    'اطلب تصحيحًا أو تصديرًا أو حذفًا وتابع تقدّمه.',
  ],
  'Submit a request': ['Faire une demande', 'تقديم طلب'],
  'Submit privacy request': ['Envoyer la demande', 'إرسال طلب الخصوصية'],
  'Request type': ['Type de demande', 'نوع الطلب'],
  'Request details': ['Détails de la demande', 'تفاصيل الطلب'],
  Export: ['Export', 'تصدير'],
  Correction: ['Correction', 'تصحيح'],
  Deletion: ['Suppression', 'حذف'],
  'In review': ['En cours d’examen', 'قيد المراجعة'],
  Resolved: ['Résolue', 'تمت المعالجة'],
  Rejected: ['Refusée', 'مرفوض'],
  Submitted: ['Envoyée', 'مُرسل'],
  Open: ['Ouverte', 'مفتوح'],
  'Personal data export': ['Export des données personnelles', 'تصدير البيانات الشخصية'],
  'Download your own account, membership, artisan and consent records. Required retained history is reviewed separately from account deactivation.':
    [
      'Téléchargez vos données de compte, d’adhésion, d’artisane et de consentement. L’historique conservé obligatoirement est examiné séparément de la désactivation.',
      'نزّل سجلات حسابك وعضويتك وبياناتك كحرفية وموافقاتك. يُراجَع السجل الواجب حفظه بشكل منفصل عن إلغاء تفعيل الحساب.',
    ],
  'Download my data': ['Télécharger mes données', 'تنزيل بياناتي'],
  'Request queue': ['File des demandes', 'قائمة الطلبات'],
  'Your requests': ['Vos demandes', 'طلباتك'],
  'Submitted {date}': ['Envoyée le {date}', 'أُرسل في {date}'],
  'Resolution: {text}': ['Résolution : {text}', 'المعالجة: {text}'],
  'Retention exceptions: {text}': [
    'Exceptions de conservation : {text}',
    'استثناءات الحفظ: {text}',
  ],
  'Save request review': ['Enregistrer l’examen', 'حفظ المراجعة'],
  'Review status': ['Statut de l’examen', 'حالة المراجعة'],
  'Resolution notes': ['Notes de résolution', 'ملاحظات المعالجة'],
  'Applicable retention exceptions': [
    'Exceptions de conservation applicables',
    'استثناءات الحفظ المطبَّقة',
  ],
  'No privacy requests.': ['Aucune demande de confidentialité.', 'لا توجد طلبات خصوصية.'],
  'Your consent history': ['Historique de vos consentements', 'سجل موافقاتك'],
  'Policy {version}': ['Politique {version}', 'السياسة {version}'],
  Withdrawn: ['Retiré', 'مسحوبة'],
  Granted: ['Accordé', 'ممنوحة'],
  Declined: ['Refusé', 'مرفوضة'],
  'Withdraw consent': ['Retirer le consentement', 'سحب الموافقة'],
  'Withdraw this consent? Related assistance permissions may be revoked.': [
    'Retirer ce consentement ? Les autorisations d’assistance liées pourront être révoquées.',
    'سحب هذه الموافقة؟ قد تُلغى صلاحيات المساعدة المرتبطة بها.',
  ],
  'No consent records yet.': ['Aucun consentement enregistré.', 'لا توجد موافقات مسجّلة بعد.'],
  // Notifications settings
  'Language and notifications.': ['Langue et notifications.', 'اللغة والإشعارات.'],
  'Choose your communication language and which optional emails you receive.': [
    'Choisissez votre langue de communication et les e-mails facultatifs que vous recevez.',
    'اختر لغة التواصل والرسائل الاختيارية التي تتلقّاها.',
  ],
  'Preferred language': ['Langue préférée', 'اللغة المفضّلة'],
  'Save language preference': ['Enregistrer la langue', 'حفظ اللغة'],
  'Preferred communication language': ['Langue de communication', 'لغة التواصل المفضّلة'],
  'To change the language of the pages, use EN · FR · ع at the top of the page.': [
    'Pour changer la langue des pages, utilisez EN · FR · ع en haut de la page.',
    'لتغيير لغة الصفحات، استخدم EN · FR · ع أعلى الصفحة.',
  ],
  'Optional email notifications': [
    'Notifications e-mail facultatives',
    'إشعارات البريد الاختيارية',
  ],
  'Save notification preferences': ['Enregistrer les préférences', 'حفظ تفضيلات الإشعارات'],
  'Saving preferences does not indicate notification delivery. Security and verification messages follow account policy.':
    [
      'L’enregistrement des préférences ne garantit pas la réception. Les messages de sécurité et de vérification suivent la politique du compte.',
      'حفظ التفضيلات لا يعني وصول الإشعارات. تتبع رسائل الأمان والتأكيد سياسة الحساب.',
    ],
  // Activity history
  'Audit history.': ['Historique d’audit.', 'سجل التدقيق.'],
  'Audit history': ['Historique d’audit', 'سجل التدقيق'],
  'Review scoped access changes and sensitive actions. Records do not include session or invitation secrets.':
    [
      'Consultez les changements d’accès et les actions sensibles. Les enregistrements n’incluent aucun secret de session ou d’invitation.',
      'راجع تغييرات الصلاحيات والإجراءات الحسّاسة. لا تتضمّن السجلات أسرار الجلسات أو الدعوات.',
    ],
  'Actor {id}': ['Auteur {id}', 'المنفّذ {id}'],
  'Organization {id}': ['Organisation {id}', 'المنظمة {id}'],
  'Reference {id}': ['Référence {id}', 'المرجع {id}'],
  'No audit events found.': ['Aucun événement trouvé.', 'لا توجد أحداث.'],
  // Help requests
  'Support cases.': ['Demandes d’aide.', 'طلبات المساعدة.'],
  'Create a private support case and follow its resolution. Organization support staff can review cases within their assigned scope.':
    [
      'Créez une demande d’aide privée et suivez sa résolution. Le personnel d’assistance peut consulter les demandes de son périmètre.',
      'أنشئ طلب مساعدة خاصًّا وتابع معالجته. يمكن لفريق الدعم مراجعة الطلبات ضمن نطاقه.',
    ],
  'Create a case': ['Créer une demande', 'إنشاء طلب'],
  'Your chat with Nasouj is below. Check it, add anything, then send.': [
    'Votre conversation avec Nasouj est ci-dessous. Vérifiez-la, complétez-la, puis envoyez.',
    'محادثتك مع نسوج أدناه. راجعها وأضف ما تريد، ثم أرسلها.',
  ],
  'Create support case': ['Créer la demande d’aide', 'إنشاء طلب المساعدة'],
  Subject: ['Objet', 'الموضوع'],
  'What do you need help with?': ['De quoi avez-vous besoin ?', 'في ماذا تحتاج المساعدة؟'],
  'Manage personal-data requests': [
    'Gérer les demandes de données personnelles',
    'إدارة طلبات البيانات الشخصية',
  ],
  'Case scope': ['Périmètre', 'نطاق الطلبات'],
  'View cases for': ['Voir les demandes de', 'عرض طلبات'],
  'My personal cases': ['Mes demandes personnelles', 'طلباتي الشخصية'],
  'Platform account support': ['Assistance des comptes de la plateforme', 'دعم حسابات المنصة'],
  'The server checks your organization support permissions before returning cases.': [
    'Le serveur vérifie vos droits d’assistance avant d’afficher les demandes.',
    'يتحقّق الخادم من صلاحيات الدعم لديك قبل عرض الطلبات.',
  ],
  Cases: ['Demandes', 'الطلبات'],
  'Update support case': ['Mettre à jour la demande', 'تحديث طلب المساعدة'],
  'Case status': ['Statut de la demande', 'حالة الطلب'],
  'Response due': ['Réponse attendue le', 'موعد الرد'],
  'Assign this case to me': ['M’attribuer cette demande', 'إسناد هذا الطلب إليّ'],
  'Send case update email': ['Envoyer un e-mail de suivi', 'إرسال بريد بالتحديث'],
  'Email accepted by the mail service. Delivery is not confirmed.': [
    'E-mail accepté par le service d’envoi. La réception n’est pas confirmée.',
    'قبلت خدمة البريد الرسالة. لم يُؤكَّد الوصول.',
  ],
  'No support cases found.': ['Aucune demande d’aide.', 'لا توجد طلبات مساعدة.'],
  // Organizations (admin)
  'Review organization profiles and record approval decisions with a reason.': [
    'Examinez les profils des organisations et enregistrez les décisions avec un motif.',
    'راجع ملفات المنظمات وسجّل قرارات القبول مع السبب.',
  ],
  'All organizations': ['Toutes les organisations', 'كل المنظمات'],
  'Pending approval': ['En attente de validation', 'في انتظار القبول'],
  'Privacy requests': ['Demandes de confidentialité', 'طلبات الخصوصية'],
  'Organization type': ['Type d’organisation', 'نوع المنظمة'],
  'All organization types': ['Tous les types', 'كل الأنواع'],
  'Latest review:': ['Dernier examen :', 'آخر مراجعة:'],
  'Record approval decision': ['Enregistrer la décision', 'تسجيل قرار القبول'],
  'Apply this organization approval decision?': [
    'Appliquer cette décision ?',
    'تطبيق قرار القبول هذا؟',
  ],
  'Review reason': ['Motif', 'سبب القرار'],
  'No organizations found.': ['Aucune organisation trouvée.', 'لا توجد منظمات.'],
  'Results pages': ['Pages de résultats', 'صفحات النتائج'],
  'Page {page} · {count} results': [
    'Page {page} · {count} résultats',
    'الصفحة {page} · {count} نتيجة',
  ],
  Previous: ['Précédent', 'السابق'],
  Next: ['Suivant', 'التالي'],
  // Admin users
  'Unable to load users.': ['Impossible de charger les utilisateurs.', 'تعذّر تحميل المستخدمين.'],
  'Account access updated. Existing sessions were revoked.': [
    'Accès du compte mis à jour. Les sessions existantes ont été fermées.',
    'حُدّثت صلاحيات الحساب. أُنهيت الجلسات الحالية.',
  ],
  'Unable to update account.': ['Impossible de mettre à jour le compte.', 'تعذّر تحديث الحساب.'],
  ADMINISTRATION: ['ADMINISTRATION', 'الإدارة'],
  'User accounts': ['Comptes utilisateurs', 'حسابات المستخدمين'],
  'Find people and manage platform access, account status and sessions.': [
    'Trouvez des personnes et gérez l’accès, le statut des comptes et les sessions.',
    'ابحث عن الأشخاص وأدر الوصول إلى المنصة وحالة الحسابات والجلسات.',
  ],
  '{count} accounts': ['{count} comptes', '{count} حساب'],
  'Search by name or email': ['Rechercher par nom ou e-mail', 'البحث بالاسم أو البريد'],
  Search: ['Rechercher', 'بحث'],
  'Platform access controls administration.': [
    'L’accès plateforme contrôle l’administration.',
    'تتحكّم صلاحية المنصة في الإدارة.',
  ],
  'Manage operators': ['Gérez les opérateurs', 'أدر المشغّلين'],
  and: ['et', 'و'],
  'manage coordinators': ['les coordinateurs', 'المنسّقين'],
  'separately. Buyer representatives belong to their company’s membership settings.': [
    'séparément. Les représentants acheteurs relèvent des paramètres de leur entreprise.',
    'بشكل منفصل. يتبع ممثّلو الشركات إعدادات العضوية في شركاتهم.',
  ],
  'User administration': ['Administration des utilisateurs', 'إدارة المستخدمين'],
  Person: ['Personne', 'الشخص'],
  Verification: ['Vérification', 'التأكيد'],
  'Platform access': ['Accès plateforme', 'صلاحية المنصة'],
  Verified: ['Vérifié', 'مؤكَّد'],
  Pending: ['En attente', 'قيد الانتظار'],
  'Platform access for {name}': ['Accès plateforme de {name}', 'صلاحية المنصة لـ {name}'],
  'Platform admin': ['Admin plateforme', 'مسؤول المنصة'],
  'Status for {name}': ['Statut de {name}', 'حالة {name}'],
  Suspended: ['Suspendu', 'معلَّق'],
  Disabled: ['Désactivé', 'معطَّل'],
  'No matching accounts.': ['Aucun compte correspondant.', 'لا توجد حسابات مطابقة.'],
  'Page {page} · {count} accounts': [
    'Page {page} · {count} comptes',
    'الصفحة {page} · {count} حساب',
  ],
  // Invitations
  'Unable to check sign-in.': [
    'Impossible de vérifier la connexion.',
    'تعذّر التحقّق من تسجيل الدخول.',
  ],
  'Join your organization.': ['Rejoignez votre organisation.', 'انضمّ إلى منظمتك.'],
  'Accept your invitation using the verified account with the invited email address.': [
    'Acceptez l’invitation avec le compte vérifié de l’adresse invitée.',
    'اقبل دعوتك بالحساب المؤكَّد الذي يحمل البريد المدعو.',
  ],
  'Invitation accepted.': ['Invitation acceptée.', 'قُبلت الدعوة.'],
  'Open your organizations': ['Ouvrir vos organisations', 'فتح منظماتك'],
  'Open the invitation link from your email to continue.': [
    'Ouvrez le lien d’invitation reçu par e-mail pour continuer.',
    'افتح رابط الدعوة من بريدك للمتابعة.',
  ],
  'Checking sign-in…': ['Vérification de la connexion…', 'جارٍ التحقّق من تسجيل الدخول…'],
  'Signed in as': ['Connecté en tant que', 'متصل باسم'],
  'Accept invitation': ['Accepter l’invitation', 'قبول الدعوة'],
  'Use a different account': ['Utiliser un autre compte', 'استخدام حساب آخر'],
  'Keep this page open while you sign in. Your invitation stays here until you accept it.': [
    'Gardez cette page ouverte pendant la connexion. Votre invitation reste ici jusqu’à son acceptation.',
    'أبقِ هذه الصفحة مفتوحة أثناء تسجيل الدخول. تبقى دعوتك هنا حتى تقبلها.',
  ],
  'If this address is eligible, a verification email has been sent. Open it in another tab, complete verification, then sign in here to accept your invitation.':
    [
      'Si cette adresse est éligible, un e-mail de vérification a été envoyé. Ouvrez-le dans un autre onglet, terminez la vérification, puis connectez-vous ici pour accepter l’invitation.',
      'إذا كان هذا العنوان مؤهلًا، فقد أُرسلت رسالة تأكيد. افتحها في علامة تبويب أخرى، وأكمل التأكيد، ثم سجّل الدخول هنا لقبول دعوتك.',
    ],
  'Invitation account options': ['Options de compte pour l’invitation', 'خيارات الحساب للدعوة'],
  'Create an account here': ['Créer un compte ici', 'إنشاء حساب هنا'],
  'I already have an account': ['J’ai déjà un compte', 'لديّ حساب مسبقًا'],
  'Verify or resend email in another tab': [
    'Vérifier ou renvoyer l’e-mail dans un autre onglet',
    'تأكيد البريد أو إعادة إرساله في علامة تبويب أخرى',
  ],
  'Reset your password in another tab': [
    'Réinitialiser le mot de passe dans un autre onglet',
    'إعادة تعيين كلمة المرور في علامة تبويب أخرى',
  ],
  // Public package page
  'On its way': ['En route', 'في الطريق'],
  'In preparation': ['En préparation', 'قيد التحضير'],
  'Craft: {craft}': ['Savoir-faire : {craft}', 'الحرفة: {craft}'],
  'Status: {status}': ['Statut : {status}', 'الحالة: {status}'],
  'We don’t recognise this code': ['Nous ne reconnaissons pas ce code', 'لم نتعرّف على هذا الرمز'],
  'Check the QR code on your package and try again.': [
    'Vérifiez le code QR sur votre colis et réessayez.',
    'تحقّق من رمز QR على طردك وحاول مرة أخرى.',
  ],
  'Made by hand by women artisans, and checked for quality by NASJ.': [
    'Fait main par des artisanes, et contrôlé par NASJ.',
    'صُنع يدويًا بأيدي حرفيات، وفحصت NASJ جودته.',
  ],
  // Order payment panel
  Yes: ['Oui', 'نعم'],
  No: ['Non', 'لا'],
  'Escrow and payment': ['Séquestre et paiement', 'الضمان والدفع'],
  'Obligation {id}': ['Obligation {id}', 'الالتزام {id}'],
  'Buyer funding {amount} TND, fee bearer: {bearer}': [
    'Financement acheteur {amount} TND, frais à la charge de : {bearer}',
    'تمويل المشتري {amount} د.ت، يتحمّل الرسوم: {bearer}',
  ],
  'Reconciliation: {status}': ['Rapprochement : {status}', 'المطابقة: {status}'],
  'Provider: {provider}': ['Prestataire : {provider}', 'المزوّد: {provider}'],
  'Mode: {mode}': ['Mode : {mode}', 'الوضع: {mode}'],
  'Provider status: {status}': ['Statut prestataire : {status}', 'حالة المزوّد: {status}'],
  'Review window: {hours} h': ['Délai d’examen : {hours} h', 'مهلة المراجعة: {hours} ساعة'],
  'B2B contract signatures': ['Signatures du contrat B2B', 'توقيعات عقد B2B'],
  'Seller signed:': ['Vendeur signé :', 'وقّع البائع:'],
  'Buyer signed:': ['Acheteur signé :', 'وقّع المشتري:'],
  'Fully signed:': ['Entièrement signé :', 'موقَّع بالكامل:'],
  'Create hosted checkout session': ['Créer une session de paiement', 'إنشاء جلسة دفع'],
  'Checkout action': ['Action de paiement', 'إجراء الدفع'],
  'Session {action}': ['Session {action}', 'الجلسة {action}'],
  'Open hosted checkout': ['Ouvrir la page de paiement', 'فتح صفحة الدفع'],
  'Verify session {action} with provider': [
    'Vérifier la session {action} auprès du prestataire',
    'التحقّق من الجلسة {action} لدى المزوّد',
  ],
  'Declare physical delivery to provider': [
    'Déclarer la livraison au prestataire',
    'إبلاغ المزوّد بالتسليم الفعلي',
  ],
  'Physical delivery evidence reference': [
    'Référence de la preuve de livraison',
    'مرجع إثبات التسليم الفعلي',
  ],
  'Cancel pending unfunded escrow': ['Annuler le séquestre non financé', 'إلغاء الضمان غير المموَّل'],
  'Cancellation reason': ['Motif d’annulation', 'سبب الإلغاء'],
  'Create payment obligation and escrow': [
    'Créer l’obligation de paiement et le séquestre',
    'إنشاء التزام الدفع والضمان',
  ],
  'Buyer email for DHMAD checkout': [
    'E-mail de l’acheteur pour le paiement DHMAD',
    'بريد المشتري للدفع عبر DHMAD',
  ],
  'Fee bearer': ['Frais à la charge de', 'متحمّل الرسوم'],
  'Initiation note': ['Note de lancement', 'ملاحظة البدء'],
  Seller: ['Vendeur', 'البائع'],
  Buyer: ['Acheteur', 'المشتري'],
  'Accept pay': ['Accepter et payer', 'القبول والدفع'],
  Complete: ['Terminer', 'إتمام'],
  Dispute: ['Contester', 'اعتراض'],
  'Request cancellation': ['Demander l’annulation', 'طلب الإلغاء'],
  'Cancel escrow': ['Annuler le séquestre', 'إلغاء الضمان'],
  'Sign contract': ['Signer le contrat', 'توقيع العقد'],
  'Awaiting payment': ['En attente de paiement', 'في انتظار الدفع'],
  'Funds secured': ['Fonds sécurisés', 'الأموال مؤمَّنة'],
};
