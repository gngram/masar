from django.db import migrations

class Migration(migrations.Migration):

    dependencies = [
        ('customization', '0005_rename_inventreesetting_masarsetting'),
    ]

    operations = [
        migrations.AlterUniqueTogether(
            name='masterbomcomponent',
            unique_together=None,
        ),
        migrations.RemoveField(
            model_name='masterbomcomponent',
            name='production_unit',
        ),
        migrations.DeleteModel(
            name='MasterBomComponent',
        ),
    ]
