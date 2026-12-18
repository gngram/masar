from django.urls import path
from identity import views

urlpatterns = [
    # Identity & unified login
    path('identity/login', views.UnifiedLoginView.as_view(), name='identity_login'),
    path('auth/logout', views.LogoutView.as_view(), name='auth_logout'),
    path('auth/me', views.CurrentUserView.as_view(), name='current_user_auth'),
    path('identity/me', views.CurrentUserView.as_view(), name='current_user_identity'),
    path('auth/change-password', views.ChangePasswordView.as_view(), name='change_password'),
    path('audit/events', views.AuditEventListView.as_view(), name='audit_events'),

    # Registration & Invite
    path('auth/register-invite', views.RegisterInviteView.as_view(), name='register_invite'),
    path('auth/my-production-units', views.MyProductionUnitsView.as_view(), name='my_pus'),

    # Dedicated Production Units
    path('auth/production-units', views.DedicatedProductionUnitsView.as_view(), name='dedicated_pus'),
    path('auth/production-units/<uuid:pu_id>', views.ProductionUnitDetailView.as_view(), name='pu_detail'),

    # Users in PU & Admin creation
    path('auth/production-units/<uuid:pu_id>/users', views.PUUsersView.as_view(), name='pu_users'),
    path('auth/production-units/<uuid:pu_id>/admin', views.CreatePUAdminView.as_view(), name='create_pu_admin'),

    # User invitation & role management in PU
    path('auth/production-units/<uuid:pu_id>/invite-user', views.InviteUserView.as_view(), name='invite_user'),
    path('auth/production-units/<uuid:pu_id>/users/<uuid:user_id>/roles', views.AddUserRoleView.as_view(), name='add_user_role'),
    path('auth/production-units/<uuid:pu_id>/users/<uuid:user_id>/roles/<str:role>', views.RemoveUserRoleView.as_view(), name='remove_user_role'),
    path('auth/production-units/<uuid:pu_id>/users/<uuid:user_id>', views.RemoveUserFromPUView.as_view(), name='remove_user_from_pu'),
    path('auth/production-units/<uuid:pu_id>/users/<uuid:user_id>/reset-password', views.AdminResetUserPasswordView.as_view(), name='admin_reset_user_password'),
    path('auth/users/<uuid:user_id>/reset-password', views.AdminResetUserPasswordView.as_view(), name='admin_reset_user_password_direct'),

    # Pipeline stages
    path('auth/production-units/<uuid:pu_id>/stages', views.PipelineStagesView.as_view(), name='pipeline_stages'),
    path('auth/production-units/<uuid:pu_id>/stages/<uuid:stage_id>', views.PipelineStageDetailView.as_view(), name='pipeline_stage_detail'),
    path('auth/production-units/<uuid:pu_id>/stages/<uuid:stage_id>/config', views.PipelineStageConfigView.as_view(), name='pipeline_stage_config'),

    # Stage finished products & BOM
    path('auth/production-units/<uuid:pu_id>/stages/<str:stage_key>/next-id', views.StageNextComponentIdView.as_view(), name='stage_next_component_id'),
    path('auth/production-units/<uuid:pu_id>/stages/<str:stage_key>/available-inputs', views.StageAvailableInputsView.as_view(), name='stage_available_inputs'),
    path('auth/production-units/<uuid:pu_id>/stages/<str:stage_key>/reserve/<uuid:product_id>', views.StageReserveComponentView.as_view(), name='stage_reserve_component'),
    path('auth/production-units/<uuid:pu_id>/stages/<str:stage_key>/release/<uuid:product_id>', views.StageReleaseComponentView.as_view(), name='stage_release_component'),
    path('auth/production-units/<uuid:pu_id>/stages/<str:stage_key>/replace-input/<uuid:product_id>', views.StageReplaceInputComponentView.as_view(), name='stage_replace_input_component'),
    path('auth/production-units/<uuid:pu_id>/stages/<str:stage_key>/discard-input/<uuid:product_id>', views.StageDiscardInputAsFaultyView.as_view(), name='stage_discard_input_component'),
    path('auth/production-units/<uuid:pu_id>/stages/<str:stage_key>/wip-outputs', views.StageWipOutputsView.as_view(), name='stage_wip_outputs'),
    path('auth/production-units/<uuid:pu_id>/stages/<str:stage_key>/wip-outputs/<uuid:wip_id>', views.StageWipOutputDetailView.as_view(), name='stage_wip_output_detail'),
    path('auth/production-units/<uuid:pu_id>/stages/<str:stage_key>/wip-outputs/<uuid:wip_id>/subcomponents', views.StageWipSubcomponentsView.as_view(), name='stage_wip_subcomponents'),
    path('auth/production-units/<uuid:pu_id>/stages/<str:stage_key>/wip-outputs/<uuid:wip_id>/finish', views.StageWipFinishView.as_view(), name='stage_wip_finish'),
    path('auth/production-units/<uuid:pu_id>/stages/<str:stage_key>/products', views.StageFinishedProductsView.as_view(), name='stage_products'),
    path('auth/production-units/<uuid:pu_id>/stages/<str:stage_key>/import-bom-lot-csv', views.StageBomLotCsvImportView.as_view(), name='stage_import_bom_lot_csv'),
    path('auth/production-units/<uuid:pu_id>/stages/<str:stage_key>/products/<uuid:product_id>', views.FinishedProductDetailView.as_view(), name='stage_product_detail'),
    path('auth/production-units/<uuid:pu_id>/products/<str:product_id>', views.FinishedProductDetailView.as_view(), name='product_detail_direct'),
    path('auth/production-units/<uuid:pu_id>/products/<uuid:product_id>/properties', views.FinishedProductDetailView.as_view(), name='stage_product_properties'),
    path('auth/production-units/<uuid:pu_id>/products/<uuid:product_id>/bom', views.FinishedProductBoMView.as_view(), name='stage_product_bom'),

    # Roles
    path('auth/production-units/<uuid:pu_id>/roles', views.CustomRolesView.as_view(), name='pu_roles'),
    path('auth/production-units/<uuid:pu_id>/roles/<str:role_key>', views.CustomRoleDetailView.as_view(), name='delete_custom_role'),

    # Tracking parameters
    path('auth/production-units/<uuid:pu_id>/parameters', views.TrackingParametersView.as_view(), name='pu_tracking_parameters'),
    path('auth/production-units/<uuid:pu_id>/parameters/<str:param_key>', views.TrackingParameterDetailView.as_view(), name='pu_tracking_parameter_detail'),
    path('auth/production-units/<uuid:pu_id>/stages/<str:stage_key>/parameters', views.StageParametersView.as_view(), name='stage_parameters'),

    # Procured components catalog (Receive -> Inspect -> Store & Kit)
    path('auth/production-units/<uuid:pu_id>/procured-components', views.ProcuredComponentsView.as_view(), name='pu_procured_components'),
    path('auth/production-units/<uuid:pu_id>/procured-components/<str:item_code>', views.ProcuredComponentDetailView.as_view(), name='pu_procured_component_detail'),

    # Work Centers under Divisions (with backward-compatible subunits/sub-assemblies aliases)
    path('auth/production-units/<uuid:pu_id>/work-centers', views.WorkCentersView.as_view(), name='pu_work_centers'),
    path('auth/production-units/<uuid:pu_id>/work-centers/<str:stage_key>', views.WorkCenterDetailView.as_view(), name='pu_work_center_detail'),
    path('auth/production-units/<uuid:pu_id>/subunits', views.WorkCentersView.as_view(), name='pu_subunits'),
    path('auth/production-units/<uuid:pu_id>/subunits/<str:stage_key>', views.WorkCenterDetailView.as_view(), name='pu_subunit_detail'),
    path('auth/production-units/<uuid:pu_id>/sub-assemblies', views.WorkCentersView.as_view(), name='pu_sub_assemblies'),
    path('auth/production-units/<uuid:pu_id>/sub-assemblies/<str:stage_key>', views.WorkCenterDetailView.as_view(), name='pu_sub_assembly_detail'),

    # Inspect action (OK vs Faulty defect recording)
    path('auth/production-units/<uuid:pu_id>/inspect/<uuid:product_id>', views.InspectProductView.as_view(), name='inspect_product'),

    # Drop faulty component in Incoming Inspection
    path('auth/production-units/<uuid:pu_id>/products/<uuid:product_id>/drop', views.DropFaultyProductView.as_view(), name='drop_faulty_product'),
    path('auth/production-units/<uuid:pu_id>/stages/<str:stage_key>/products/<uuid:product_id>/drop', views.DropFaultyProductView.as_view(), name='stage_drop_faulty_product'),

    # Resolve / Fix or Keep Faulty component in its respective Work Center
    path('auth/production-units/<uuid:pu_id>/products/<uuid:product_id>/resolve-faulty', views.ResolveFaultyProductView.as_view(), name='resolve_faulty_product'),
    path('auth/production-units/<uuid:pu_id>/stages/<str:stage_key>/products/<uuid:product_id>/resolve-faulty', views.ResolveFaultyProductView.as_view(), name='stage_resolve_faulty_product'),

    # Parameter carry-forward across units
    path('auth/production-units/<uuid:pu_id>/stages/<str:stage_key>/record-parameters', views.RecordStageParametersView.as_view(), name='stage_record_parameters'),

    # Workstation Instructions PDF & Slide Viewer APIs
    path('auth/production-units/<uuid:pu_id>/stages/<str:stage_key>/instructions-pdf', views.StageInstructionsPdfByKeyView.as_view(), name='stage_instructions_pdf_by_key'),
    path('auth/production-units/<uuid:pu_id>/stages/<str:stage_key>/instructions-pdf/slides', views.StageInstructionsSlidesMetaView.as_view(), name='stage_instructions_slides_meta'),
    path('auth/production-units/<uuid:pu_id>/stages/<str:stage_key>/instructions-pdf/slides/<int:slide_num>', views.StageInstructionsSlideImageView.as_view(), name='stage_instructions_slide_image'),

    # Component PDF Parameter Attachment Upload & Download APIs
    path('auth/production-units/<uuid:pu_id>/stages/<str:stage_key>/parameter-pdfs', views.StageParameterPdfUploadView.as_view(), name='stage_parameter_pdf_upload'),
    path('auth/production-units/<uuid:pu_id>/parameter-pdfs/<uuid:attachment_id>', views.ComponentParameterPdfDownloadView.as_view(), name='component_parameter_pdf_download'),

    # Public product inquiry submission (About page)
    path('public/contact', views.PublicContactInquiryView.as_view(), name='public_contact_inquiry'),
]

