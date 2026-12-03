from django.contrib import admin
from django.utils.html import format_html
from .models import Ticket, StatusTicket


@admin.register(Ticket)
class TicketAdmin(admin.ModelAdmin):
    list_display = [
        'ticket_code',
        'account',
        'passage_route',
        'departure_time',
        'status_display',
        'payment_method',
        'price_paid',
        'purchase_datetime',
    ]
    list_filter = ['status', 'payment_method', 'purchase_datetime']
    search_fields = ['ticket_code', 'account__username', 'account__email', 'passage__id']
    readonly_fields = [
        'ticket_code', 'account', 'passage', 'purchase_datetime',
        'price_paid', 'created_at', 'updated_at'
    ]
    fieldsets = (
        ('Informações do Ticket', {
            'fields': ('ticket_code', 'account', 'passage', 'status')
        }),
        ('Detalhes da Compra', {
            'fields': ('purchase_datetime', 'payment_method', 'subtype_card', 'price_paid')
        }),
        ('Auditoria', {
            'fields': ('created_at', 'updated_at')
        }),
    )

    def passage_route(self, obj):
        """Mostra rota da passagem (origem -> destino)"""
        return f"{obj.passage.origin.name} → {obj.passage.destination.name}"
    passage_route.short_description = "Rota"

    def departure_time(self, obj):
        """Data/hora de partida formatada"""
        return obj.passage.departure_time
    departure_time.short_description = "Partida"
    departure_time.admin_order_field = 'passage__departure_time'

    def status_display(self, obj):
        """Status com cor para melhor visualização"""
        colors = {
            StatusTicket.RESERVED: 'orange',
            StatusTicket.EMITTED: 'green',
            StatusTicket.CANCELED: 'red',
            StatusTicket.REIMBURSED: 'blue',
        }
        color = colors.get(obj.status, 'black')
        return format_html(
            '<span style="color: {};">{}</span>',
            color,
            obj.get_status_display()
        )
    status_display.short_description = "Status"
