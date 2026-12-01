from django.db import migrations

class Migration(migrations.Migration):

    dependencies = [
        ('customization', '0006_alter_masterbomcomponent_unique_together_and_more'),
        ('identity', '0007_alter_procuredcomponent_unique_together_and_more'),
    ]

    operations = [
        migrations.DeleteModel(
            name='ComponentPropertyDefinition',
        ),
    ]
