from django.db import models
from django.utils.text import slugify
from django.utils.translation import gettext_lazy as _


class Event(models.Model):
    LANDING_STANDARD = 'standard'
    LANDING_WOMEN = 'women'
    LANDING_CHOICES = [
        (LANDING_STANDARD, _('Standard')),
        (LANDING_WOMEN, _('PizzaPitch Women (Techstars Startup Week)')),
    ]

    title = models.CharField(max_length=200)
    slug = models.SlugField(max_length=220, unique=True, blank=True)
    tagline = models.CharField(max_length=200, blank=True)
    description = models.TextField(blank=True)
    hero_headline = models.TextField(
        blank=True,
        help_text='Big headline on the landing page. One line per row (each row is shown on its own line). Leave blank to use the default.',
    )

    date = models.DateField()
    time = models.TimeField()
    place = models.CharField(max_length=200)
    city = models.CharField(max_length=100, blank=True)
    location_url = models.URLField(
        blank=True,
        help_text='Link to the venue on a map (Google Maps, Yandex Maps, etc.). When set, the place name on the site links here.',
    )

    hero_photo = models.ImageField(upload_to='events/hero/', blank=True, null=True)

    guest_price = models.DecimalField(max_digits=10, decimal_places=0, default=0)
    startup_price = models.DecimalField(max_digits=10, decimal_places=0, default=0)
    currency = models.CharField(max_length=10, default='UZS')

    capacity = models.PositiveIntegerField(null=True, blank=True)
    guest_cap = models.PositiveIntegerField(
        default=50, verbose_name=_('Guest cap'),
        help_text=_('Max number of guest applications (non-rejected) accepted for this event.'),
    )
    is_active = models.BooleanField(
        default=True, verbose_name=_('Active'),
        help_text=_(
            'Visible and open at its own page (/<slug>/). Several events can be active at the '
            'same time. The site root (/) shows whichever event has "Show on homepage" checked, '
            'or — if none do — the soonest-dated active event.',
        ),
    )
    show_on_homepage = models.BooleanField(
        default=False, verbose_name=_('Show on homepage'),
        help_text=_(
            'This event appears at the site root (/) instead of whichever active event has the '
            'soonest date. Only one event can be flagged at a time — checking this box here '
            'unchecks it everywhere else.',
        ),
    )

    startup_registration_open = models.BooleanField(
        default=True, verbose_name=_('Startup registration open'),
        help_text=_('When off, startups cannot apply and the option is hidden from visitors.'),
    )
    guest_registration_open = models.BooleanField(
        default=True, verbose_name=_('Guest registration open'),
        help_text=_('When off, guests cannot apply and the option is hidden from visitors.'),
    )
    landing_page = models.CharField(
        max_length=20, choices=LANDING_CHOICES, default=LANDING_STANDARD,
        verbose_name=_('Registration page'),
        help_text=_('Which registration page visitors see while this is the current event.'),
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['date', 'time']

    def __str__(self):
        return f'{self.title} ({self.date})'

    def save(self, *args, **kwargs):
        if not self.slug:
            base_slug = slugify(self.title) or 'event'
            slug = base_slug
            qs = Event.objects.exclude(pk=self.pk) if self.pk else Event.objects.all()
            suffix = 2
            while qs.filter(slug=slug).exists():
                slug = f'{base_slug}-{suffix}'
                suffix += 1
            self.slug = slug
        super().save(*args, **kwargs)
        if self.show_on_homepage:
            Event.objects.exclude(pk=self.pk).update(show_on_homepage=False)


class Expert(models.Model):
    """A mentor/judge featured on the landing page's "Experts" section.

    Not tied to a specific Event — it's a standing roster shown on every event page.
    """

    name = models.CharField(max_length=150)
    position = models.CharField(max_length=150, help_text='Role and/or company, e.g. "Partner, Acme Ventures".')
    photo = models.ImageField(upload_to='events/experts/')
    order = models.PositiveIntegerField(default=0, help_text='Lower numbers show first.')
    is_visible = models.BooleanField(default=True, verbose_name=_('Show on site'))

    class Meta:
        ordering = ['order', 'id']

    def __str__(self):
        return self.name


class Partner(models.Model):
    """A sponsor/partner logo shown in the landing page's scrolling ribbon.

    Not tied to a specific Event — it's a standing roster shown on every event page.
    """

    name = models.CharField(max_length=150)
    logo = models.ImageField(upload_to='events/partners/')
    website = models.URLField(blank=True, help_text='Optional — the logo links here when set.')
    order = models.PositiveIntegerField(default=0, help_text='Lower numbers show first.')
    is_visible = models.BooleanField(default=True, verbose_name=_('Show on site'))

    class Meta:
        ordering = ['order', 'id']

    def __str__(self):
        return self.name


class PartnerInquiry(models.Model):
    """A "become a partner" lead submitted from the landing page popup."""

    email = models.EmailField()
    message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = 'Partner inquiries'

    def __str__(self):
        return self.email


class Application(models.Model):
    STARTUP = 'startup'
    GUEST = 'guest'
    TYPE_CHOICES = [
        (STARTUP, _('Startup')),
        (GUEST, _('Guest')),
    ]

    STATUS_PENDING = 'pending'
    STATUS_APPROVED = 'approved'
    STATUS_REJECTED = 'rejected'
    STATUS_CHOICES = [
        (STATUS_PENDING, _('Pending')),
        (STATUS_APPROVED, _('Approved')),
        (STATUS_REJECTED, _('Rejected')),
    ]

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name='applications')
    applicant_type = models.CharField(max_length=10, choices=TYPE_CHOICES)
    name = models.CharField(max_length=150)
    email = models.EmailField()
    phone = models.CharField(max_length=30, blank=True)
    telegram = models.CharField(max_length=100, blank=True)

    # startup-only fields
    project = models.CharField(max_length=150, blank=True)
    link = models.CharField(
        max_length=300, blank=True,
        help_text='Must be a public link (no login/access request) — private links cannot be opened during review.',
    )
    pitch = models.TextField(blank=True)

    # guest-only fields
    company = models.CharField(max_length=150, blank=True)
    why = models.TextField(blank=True)

    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=STATUS_PENDING)
    photo_consent = models.BooleanField(
        default=False, verbose_name=_('Photo/video consent'),
        help_text=_('Applicant agreed to appear in event photos/video shared by PizzaPitch (required at registration).'),
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.name} → {self.event} ({self.get_applicant_type_display()})'


class Subscriber(models.Model):
    """Email left on the between-events waitlist form."""

    email = models.EmailField(unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.email


class BotSession(models.Model):
    """Where a Telegram user is in the registration conversation with the bot.

    One row per private chat. `data` holds the answers collected so far; the
    finished Application is created once the last step is answered.
    """

    chat_id = models.BigIntegerField(unique=True)
    lang = models.CharField(max_length=2, default='ru')
    step = models.CharField(max_length=30, default='lang')
    data = models.JSONField(default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Telegram bot profile'
        verbose_name_plural = 'Telegram bot profiles'

    def __str__(self):
        return f'{self.chat_id} @ {self.step}'
