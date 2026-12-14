from django.urls import path
from customization import views

urlpatterns = [
    # Settings status & config
    path('settings', views.SettingsView.as_view(), name='portal_settings'),
    path('cards/settings', views.SettingsView.as_view(), name='cards_settings'),

    # Master BoM & Component Properties
    path('settings/bom-components', views.MasterBomComponentListView.as_view(), name='master_bom_components'),
    path('settings/bom-components/import-csv', views.MasterBomComponentCsvImportView.as_view(), name='master_bom_components_import_csv'),
    path('settings/bom-components/<str:component_id>', views.MasterBomComponentDetailView.as_view(), name='master_bom_component_detail'),
    path('settings/component-properties', views.ComponentPropertyDefinitionListView.as_view(), name='component_property_definitions'),
    path('settings/component-properties/import-csv', views.ComponentPropertyCsvImportView.as_view(), name='component_property_definitions_import_csv'),
    path('settings/component-properties/<str:property_key>', views.ComponentPropertyDefinitionDetailView.as_view(), name='component_property_definition_detail'),

    # Stage & Workflow Customization
    path('settings/stages', views.StageCustomizationListView.as_view(), name='stage_customization'),
    path('settings/stages/reorder', views.StageReorderView.as_view(), name='stage_customization_reorder'),
    path('settings/stages/<uuid:stage_id>', views.StageCustomizationDetailView.as_view(), name='stage_customization_detail'),
    path('settings/stages/<uuid:stage_id>/instructions-pdf', views.StageInstructionsPdfView.as_view(), name='stage_instructions_pdf'),
]

