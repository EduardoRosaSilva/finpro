from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('gestao', '0007_rls_postgres'),
    ]

    operations = [
        migrations.AddField(
            model_name='transacao',
            name='grupo_parcela',
            field=models.UUIDField(blank=True, db_index=True, null=True),
        ),
        migrations.AddIndex(
            model_name='transacao',
            index=models.Index(fields=['conta', 'grupo_parcela'], name='idx_conta_grupo_parcela'),
        ),
    ]