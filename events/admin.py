from django.contrib import admin
from modeltranslation.admin import TranslationAdmin
from unfold.admin import ModelAdmin, TabularInline

from .models import Application, BotSession, Event, Expert, Partner, PartnerInquiry, Subscriber


class ApplicationInline(TabularInline):
    model = Application
    extra = 0
    fields = ('name', 'email', 'applicant_type', 'status', 'created_at')
    readonly_fields = ('created_at',)
    show_change_link = True


@admin.register(Event)
class EventAdmin(TranslationAdmin, ModelAdmin):
    list_display = ('title', 'date', 'time', 'place', 'is_active', 'application_count')
    list_filter = ('is_active', 'date')
    search_fields = ('title', 'place', 'city')
    prepopulated_fields = {'slug': ('title',)}
    date_hierarchy = 'date'
    fields = (
        'title', 'slug', 'tagline', 'description', 'hero_headline',
        'date', 'time', 'place', 'city', 'location_url',
        'hero_photo',
        'guest_price', 'startup_price', 'currency',
        'capacity', 'is_active',
        'startup_registration_open', 'guest_registration_open',
        'landing_page',
    )
    inlines = [ApplicationInline]

    @admin.display(description='Applications')
    def application_count(self, obj):
        return obj.applications.count()


@admin.register(Expert)
class ExpertAdmin(TranslationAdmin, ModelAdmin):
    list_display = ('name', 'position', 'order', 'is_visible')
    list_editable = ('is_visible',)
    search_fields = ('name', 'position')


@admin.register(Partner)
class PartnerAdmin(ModelAdmin):
    list_display = ('name', 'order', 'is_visible')
    list_editable = ('is_visible',)
    search_fields = ('name',)


@admin.register(PartnerInquiry)
class PartnerInquiryAdmin(ModelAdmin):
    list_display = ('email', 'created_at')
    search_fields = ('email', 'message')
    readonly_fields = ('created_at',)


@admin.register(Application)
class ApplicationAdmin(ModelAdmin):
    list_display = ('name', 'email', 'phone', 'telegram', 'event', 'applicant_type', 'status', 'created_at')
    list_filter = ('status', 'applicant_type', 'event')
    search_fields = ('name', 'email', 'phone', 'telegram', 'project', 'company')
    list_editable = ('status',)
    readonly_fields = ('created_at',)
    autocomplete_fields = ('event',)


@admin.register(Subscriber)
class SubscriberAdmin(ModelAdmin):
    list_display = ('email', 'created_at')
    search_fields = ('email',)
    readonly_fields = ('created_at',)


@admin.register(BotSession)
class BotSessionAdmin(ModelAdmin):
    """Profiles collected by the Telegram registration bot (phone, name, email, ...).

    Separate from Application: deleting a person's applications does not delete
    their bot profile. Delete the profile here to make the bot ask for everything again.
    """

    list_display = ('chat_id', 'profile_name', 'profile_phone', 'profile_telegram', 'lang', 'step', 'updated_at')
    search_fields = ('chat_id', 'data')
    readonly_fields = ('chat_id', 'updated_at')

    @admin.display(description='Name')
    def profile_name(self, obj):
        return obj.data.get('name', '')

    @admin.display(description='Phone')
    def profile_phone(self, obj):
        return obj.data.get('phone', '')

    @admin.display(description='Telegram')
    def profile_telegram(self, obj):
        return obj.data.get('telegram', '')

