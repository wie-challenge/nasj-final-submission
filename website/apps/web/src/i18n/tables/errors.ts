import type { Table } from './types';

// Messages the API sends back; lib/api.ts translates them where errors are created.
export const errors: Table = {
  // Shown by the web app itself
  'The request took too long. Please try again.': [
    'La requête a pris trop de temps. Réessayez.',
    'استغرق الطلب وقتًا طويلًا. حاول مرة أخرى.',
  ],
  'The service is temporarily unavailable. Please try again.': [
    'Le service est momentanément indisponible. Réessayez.',
    'الخدمة غير متاحة مؤقتًا. حاول مرة أخرى.',
  ],
  'Unable to complete this request.': [
    'Impossible de traiter cette demande.',
    'تعذّر إتمام هذا الطلب.',
  ],
  'Unable to complete this request. Please try again.': [
    'Impossible de traiter cette demande. Réessayez.',
    'تعذّر إتمام هذا الطلب. حاول مرة أخرى.',
  ],
  'Request reference: {id}': ['Référence de la requête : {id}', 'مرجع الطلب: {id}'],
  // Sign-in service
  'Invalid email or password': [
    'E-mail ou mot de passe incorrect',
    'البريد الإلكتروني أو كلمة المرور غير صحيحة',
  ],
  'Email not verified': ['E-mail non vérifié', 'البريد الإلكتروني غير مؤكَّد'],
  'User already exists. Use another email.': [
    'Ce compte existe déjà. Utilisez une autre adresse e-mail.',
    'هذا الحساب موجود مسبقًا. استخدم بريدًا إلكترونيًا آخر.',
  ],
  'User already exists.': ['Ce compte existe déjà.', 'هذا الحساب موجود مسبقًا.'],
  'Invalid email': ['Adresse e-mail invalide', 'بريد إلكتروني غير صالح'],
  'Password too short': ['Mot de passe trop court', 'كلمة المرور قصيرة جدًا'],
  'Password too long': ['Mot de passe trop long', 'كلمة المرور طويلة جدًا'],
  'Sign-in unsuccessful.': ['Connexion impossible.', 'تعذّر تسجيل الدخول.'],
  'Invalid token': ['Lien invalide', 'رابط غير صالح'],
  'Too many requests. Please try again later.': [
    'Trop de tentatives. Réessayez plus tard.',
    'محاولات كثيرة. حاول لاحقًا.',
  ],
  'If this address can be registered, check your inbox to verify it.': [
    'Si cette adresse peut être inscrite, consultez votre boîte de réception pour la vérifier.',
    'إذا كان بالإمكان تسجيل هذا العنوان، فتحقّق من بريدك الوارد لتأكيده.',
  ],
  'If an account matches, check your inbox.': [
    'Si un compte correspond, consultez votre boîte de réception.',
    'إذا وُجد حساب مطابق، فتحقّق من بريدك الوارد.',
  ],
  // API
  'A pending invitation already exists for this address.': [
    'Une invitation est déjà en attente pour cette adresse.',
    'توجد دعوة معلّقة لهذا العنوان مسبقًا.',
  ],
  'Accept the request first.': ['Acceptez d’abord la demande.', 'اقبل الطلب أولًا.'],
  'Add your billing and delivery details before sending.': [
    'Ajoutez vos informations de facturation et de livraison avant l’envoi.',
    'أضف معلومات الفوترة والتسليم قبل الإرسال.',
  ],
  'Add your billing and delivery details first.': [
    'Ajoutez d’abord vos informations de facturation et de livraison.',
    'أضف معلومات الفوترة والتسليم أولًا.',
  ],
  'Administrative browsing of personal wellness data is forbidden.': [
    'La consultation administrative des données de bien-être personnelles est interdite.',
    'يُمنع الاطّلاع الإداري على بيانات الصحة الشخصية.',
  ],
  'Administrator access is required.': [
    'Un accès administrateur est requis.',
    'يلزم وصول المسؤول.',
  ],
  'An active verified account is required.': [
    'Un compte actif et vérifié est requis.',
    'يلزم حساب نشط ومؤكَّد.',
  ],
  'An approved association membership is required.': [
    'Une adhésion à une association approuvée est requise.',
    'تلزم عضوية في جمعية مقبولة.',
  ],
  'An approved company membership is required.': [
    'Une adhésion à une entreprise approuvée est requise.',
    'تلزم عضوية في شركة مقبولة.',
  ],
  'Another NASJ reviewer must review this application.': [
    'Un·e autre membre de NASJ doit examiner cette demande.',
    'يجب أن يراجع هذا الطلب عضو آخر في NASJ.',
  ],
  'Another organization manager must change your roles.': [
    'Un·e autre responsable de l’organisation doit modifier vos rôles.',
    'يجب أن يغيّر أدوارك مسؤول آخر في المنظمة.',
  ],
  'Artisanes are already assigned.': [
    'Les artisanes sont déjà affectées.',
    'الحرفيات معيَّنات مسبقًا.',
  ],
  'Assign the artisanes first.': ['Affectez d’abord les artisanes.', 'عيّن الحرفيات أولًا.'],
  'Attach a PNG, JPEG or WebP photo, or a PDF.': [
    'Joignez une photo PNG, JPEG ou WebP, ou un PDF.',
    'أرفق صورة PNG أو JPEG أو WebP، أو ملف PDF.',
  ],
  'Catalog items already have a price.': [
    'Les articles du catalogue ont déjà un prix.',
    'منتجات الكتالوج لها سعر مسبقًا.',
  ],
  'Choose a file no larger than 4 MB.': [
    'Choisissez un fichier de 4 Mo maximum.',
    'اختر ملفًا لا يتجاوز 4 ميغابايت.',
  ],
  'Choose an approved association.': [
    'Choisissez une association approuvée.',
    'اختر جمعية مقبولة.',
  ],
  'Choose artisanes who work with your association.': [
    'Choisissez des artisanes qui travaillent avec votre association.',
    'اختر حرفيات يعملن مع جمعيتك.',
  ],
  'Date must use YYYY-MM-DD format.': [
    'La date doit être au format AAAA-MM-JJ.',
    'يجب أن يكون التاريخ بصيغة YYYY-MM-DD.',
  ],
  'Enter the current six-digit code from your authenticator.': [
    'Saisissez le code à six chiffres actuel de votre application d’authentification.',
    'أدخل الرمز الحالي المكوّن من ستة أرقام من تطبيق المصادقة.',
  ],
  'File not found.': ['Fichier introuvable.', 'الملف غير موجود.'],
  'Invitation not found.': ['Invitation introuvable.', 'الدعوة غير موجودة.'],
  'Keep at least one active verified administrator.': [
    'Gardez au moins un administrateur actif et vérifié.',
    'احتفظ بمسؤول واحد نشط ومؤكَّد على الأقل.',
  ],
  'Live Nasouj replies are not configured.': [
    'Les réponses en direct de Nasouj ne sont pas configurées.',
    'ردود نسوج المباشرة غير مهيّأة.',
  ],
  'Membership not found.': ['Adhésion introuvable.', 'العضوية غير موجودة.'],
  'Nasouj cannot read files right now.': [
    'Nasouj ne peut pas lire de fichiers pour le moment.',
    'لا يستطيع نسوج قراءة الملفات حاليًا.',
  ],
  'Nasouj is temporarily unavailable.': [
    'Nasouj est momentanément indisponible.',
    'نسوج غير متاح مؤقتًا.',
  ],
  'No price is waiting for review.': [
    'Aucun prix n’attend de vérification.',
    'لا يوجد سعر ينتظر المراجعة.',
  ],
  'No price is waiting for you.': ['Aucun prix ne vous attend.', 'لا يوجد سعر ينتظرك.'],
  'Only an artisane with her own login can see this page.': [
    'Seule une artisane disposant de son propre accès peut voir cette page.',
    'لا يمكن رؤية هذه الصفحة إلا لحرفية لديها حساب خاص بها.',
  ],
  'Only organization managers may delegate manager access.': [
    'Seuls les responsables de l’organisation peuvent déléguer l’accès responsable.',
    'لا يمنح صلاحية المسؤول إلا مسؤولو المنظمة.',
  ],
  'Only pending invitations can be cancelled.': [
    'Seules les invitations en attente peuvent être annulées.',
    'لا يمكن إلغاء إلا الدعوات المعلّقة.',
  ],
  'Only pending invitations can be resent.': [
    'Seules les invitations en attente peuvent être renvoyées.',
    'لا يمكن إعادة إرسال إلا الدعوات المعلّقة.',
  ],
  'Only the company and the association can rate this order.': [
    'Seules l’entreprise et l’association peuvent évaluer cette commande.',
    'لا يقيّم هذه الطلبية إلا الشركة والجمعية.',
  ],
  'Only the company can answer this price.': [
    'Seule l’entreprise peut répondre à ce prix.',
    'لا يردّ على هذا السعر إلا الشركة.',
  ],
  'Only the company can cancel its order.': [
    'Seule l’entreprise peut annuler sa commande.',
    'لا يلغي الطلبية إلا الشركة.',
  ],
  'Only the company can confirm delivery.': [
    'Seule l’entreprise peut confirmer la livraison.',
    'لا يؤكّد التسليم إلا الشركة.',
  ],
  'Order not found.': ['Commande introuvable.', 'الطلبية غير موجودة.'],
  'Organization not found.': ['Organisation introuvable.', 'المنظمة غير موجودة.'],
  'Pass the quality check first.': [
    'Le contrôle qualité doit d’abord être validé.',
    'يجب اجتياز فحص الجودة أولًا.',
  ],
  'Please wait before starting another conversation.': [
    'Patientez avant de commencer une autre conversation.',
    'انتظر قليلًا قبل بدء محادثة أخرى.',
  ],
  'Please wait for the last recording to finish.': [
    'Attendez la fin du dernier enregistrement.',
    'انتظر انتهاء التسجيل الأخير.',
  ],
  'Product not found.': ['Produit introuvable.', 'المنتج غير موجود.'],
  'Record between 1 and 30 seconds, then try again.': [
    'Enregistrez entre 1 et 30 secondes, puis réessayez.',
    'سجّل بين ثانية و30 ثانية، ثم حاول مرة أخرى.',
  ],
  'Refresh the page and try again.': [
    'Actualisez la page et réessayez.',
    'حدّث الصفحة وحاول مرة أخرى.',
  ],
  'Save the organization registration number first.': [
    'Enregistrez d’abord le numéro d’immatriculation de l’organisation.',
    'احفظ رقم تسجيل المنظمة أولًا.',
  ],
  'She already has her own login.': ['Elle a déjà son propre accès.', 'لديها حساب خاص بها مسبقًا.'],
  'Sign in again before changing account security.': [
    'Reconnectez-vous avant de modifier la sécurité du compte.',
    'سجّل الدخول من جديد قبل تغيير أمان الحساب.',
  ],
  'Sign in again before deactivating your account.': [
    'Reconnectez-vous avant de désactiver votre compte.',
    'سجّل الدخول من جديد قبل إلغاء تفعيل حسابك.',
  ],
  'Sign in to continue.': ['Connectez-vous pour continuer.', 'سجّل الدخول للمتابعة.'],
  'Sign in with an active verified account.': [
    'Connectez-vous avec un compte actif et vérifié.',
    'سجّل الدخول بحساب نشط ومؤكَّد.',
  ],
  'Sign in with the invited email address.': [
    'Connectez-vous avec l’adresse e-mail invitée.',
    'سجّل الدخول بالبريد الإلكتروني الذي وصلته الدعوة.',
  ],
  'Support case not found.': ['Demande d’aide introuvable.', 'طلب المساعدة غير موجود.'],
  'The applicant must upload proof of representative authority.': [
    'Le demandeur doit téléverser une preuve de pouvoir de représentation.',
    'يجب على مقدّم الطلب رفع إثبات صفة التمثيل.',
  ],
  'The association has not recorded this payment yet.': [
    'L’association n’a pas encore enregistré ce paiement.',
    'لم تسجّل الجمعية هذه الدفعة بعد.',
  ],
  'The association has not sent this order to NASJ yet.': [
    'L’association n’a pas encore envoyé cette commande à NASJ.',
    'لم ترسل الجمعية هذه الطلبية إلى NASJ بعد.',
  ],
  'The inviter no longer has permission to add members.': [
    'La personne qui a invité n’a plus le droit d’ajouter des membres.',
    'لم يعد لصاحب الدعوة صلاحية إضافة أعضاء.',
  ],
  'This account is already linked to an artisane.': [
    'Ce compte est déjà lié à une artisane.',
    'هذا الحساب مرتبط بحرفية مسبقًا.',
  ],
  'This account is unavailable.': ['Ce compte est indisponible.', 'هذا الحساب غير متاح.'],
  'This artisane does not work with your association.': [
    'Cette artisane ne travaille pas avec votre association.',
    'هذه الحرفية لا تعمل مع جمعيتك.',
  ],
  'She is already on this order.': [
    'Elle fait déjà partie de cette commande.',
    'هي ضمن هذه الطلبية بالفعل.',
  ],
  'This artisane is not on this order.': [
    'Cette artisane ne fait pas partie de cette commande.',
    'هذه الحرفية ليست ضمن هذه الطلبية.',
  ],
  'This code is not recognised.': ['Ce code n’est pas reconnu.', 'هذا الرمز غير معروف.'],
  'This file is empty.': ['Ce fichier est vide.', 'هذا الملف فارغ.'],
  'This file is no longer available. Attach it again.': [
    'Ce fichier n’est plus disponible. Joignez-le à nouveau.',
    'لم يعد هذا الملف متاحًا. أرفقه مرة أخرى.',
  ],
  'This file is not a valid PDF.': [
    'Ce fichier n’est pas un PDF valide.',
    'هذا الملف ليس PDF صالحًا.',
  ],
  'This image is no longer available.': [
    'Cette image n’est plus disponible.',
    'لم تعد هذه الصورة متاحة.',
  ],
  'This invitation has already been used.': [
    'Cette invitation a déjà été utilisée.',
    'استُخدمت هذه الدعوة مسبقًا.',
  ],
  'This invitation is invalid, expired or already used.': [
    'Cette invitation est invalide, expirée ou déjà utilisée.',
    'هذه الدعوة غير صالحة أو منتهية أو مستخدمة مسبقًا.',
  ],
  'This invoice is not available yet.': [
    'Cette facture n’est pas encore disponible.',
    'هذه الفاتورة غير متاحة بعد.',
  ],
  'This membership is no longer active.': [
    'Cette adhésion n’est plus active.',
    'لم تعد هذه العضوية نشطة.',
  ],
  'This order has no QR code yet.': [
    'Cette commande n’a pas encore de code QR.',
    'ليس لهذه الطلبية رمز QR بعد.',
  ],
  'This order has no price yet.': [
    'Cette commande n’a pas encore de prix.',
    'ليس لهذه الطلبية سعر بعد.',
  ],
  'This organization is not assigned to you.': [
    'Cette organisation ne vous est pas attribuée.',
    'هذه المنظمة غير مسندة إليك.',
  ],
  'This organization is not waiting for review.': [
    'Cette organisation n’attend pas d’examen.',
    'هذه المنظمة لا تنتظر المراجعة.',
  ],
  'This price is already being reviewed.': [
    'Ce prix est déjà en cours de vérification.',
    'هذا السعر قيد المراجعة مسبقًا.',
  ],
  'This product is no longer available.': [
    'Ce produit n’est plus disponible.',
    'لم يعد هذا المنتج متاحًا.',
  ],
  'This request belongs to another association.': [
    'Cette demande appartient à une autre association.',
    'هذا الطلب يخصّ جمعية أخرى.',
  ],
  'This request has already been resolved.': [
    'Cette demande a déjà été traitée.',
    'عولج هذا الطلب مسبقًا.',
  ],
  'Too many files for now. Try again in an hour.': [
    'Trop de fichiers pour le moment. Réessayez dans une heure.',
    'ملفات كثيرة حاليًا. حاول بعد ساعة.',
  ],
  'Too many recordings for now. Try again in an hour.': [
    'Trop d’enregistrements pour le moment. Réessayez dans une heure.',
    'تسجيلات كثيرة حاليًا. حاول بعد ساعة.',
  ],
  'Upload a PNG, JPEG or WebP image.': [
    'Téléversez une image PNG, JPEG ou WebP.',
    'ارفع صورة PNG أو JPEG أو WebP.',
  ],
  'Upload the payment proof again.': [
    'Téléversez à nouveau la preuve de paiement.',
    'ارفع إثبات الدفع مرة أخرى.',
  ],
  'Upload the photo again.': ['Téléversez à nouveau la photo.', 'ارفع الصورة مرة أخرى.'],
  'Upload the product photo again.': [
    'Téléversez à nouveau la photo du produit.',
    'ارفع صورة المنتج مرة أخرى.',
  ],
  'Upload the registration and representative authority PDFs.': [
    'Téléversez les PDF d’immatriculation et de pouvoir de représentation.',
    'ارفع ملفّي PDF للتسجيل وصفة التمثيل.',
  ],
  'User not found.': ['Utilisateur introuvable.', 'المستخدم غير موجود.'],
  'Voice input is not configured.': [
    'La saisie vocale n’est pas configurée.',
    'الإدخال الصوتي غير مهيّأ.',
  ],
  'Voice input is temporarily unavailable.': [
    'La saisie vocale est momentanément indisponible.',
    'الإدخال الصوتي غير متاح مؤقتًا.',
  ],
  'You already accepted this request.': [
    'Vous avez déjà accepté cette demande.',
    'قبلت هذا الطلب مسبقًا.',
  ],
  'You can only belong to one company or association.': [
    'Vous ne pouvez appartenir qu’à une seule entreprise ou association.',
    'لا يمكنك الانتماء إلا إلى شركة أو جمعية واحدة.',
  ],
  'You can only upload files for your own organization.': [
    'Vous ne pouvez téléverser des fichiers que pour votre organisation.',
    'لا يمكنك رفع الملفات إلا لمنظمتك.',
  ],
  'You can rate an order once it is delivered.': [
    'Vous pourrez évaluer la commande une fois livrée.',
    'يمكنك تقييم الطلبية بعد تسليمها.',
  ],
  'You do not have access to this file.': [
    'Vous n’avez pas accès à ce fichier.',
    'ليس لديك صلاحية الوصول إلى هذا الملف.',
  ],
  'You do not have access to this invoice.': [
    'Vous n’avez pas accès à cette facture.',
    'ليس لديك صلاحية الوصول إلى هذه الفاتورة.',
  ],
  'You do not have permission for this action.': [
    'Vous n’avez pas l’autorisation pour cette action.',
    'ليست لديك صلاحية هذا الإجراء.',
  ],
  'You do not have permission for this resource.': [
    'Vous n’avez pas l’autorisation pour cette ressource.',
    'ليست لديك صلاحية الوصول إلى هذا المورد.',
  ],
  'You do not have permission in this organization.': [
    'Vous n’avez pas d’autorisation dans cette organisation.',
    'ليست لديك صلاحية في هذه المنظمة.',
  ],
  'Your cart is empty.': ['Votre panier est vide.', 'سلتك فارغة.'],
  'Your proof must be a PDF file.': [
    'Votre justificatif doit être un fichier PDF.',
    'يجب أن يكون إثباتك ملف PDF.',
  ],
  'Your role does not include this action.': [
    'Votre rôle ne permet pas cette action.',
    'دورك لا يشمل هذا الإجراء.',
  ],
};
