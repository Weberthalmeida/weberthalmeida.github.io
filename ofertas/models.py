from django.db import models


class Nicho(models.Model):
    nome = models.CharField(max_length=60)
    category_id = models.CharField(max_length=20, help_text='ID da categoria no ML, ex: MLB1000')

    class Meta:
        ordering = ['nome']
        verbose_name_plural = 'nichos'

    def __str__(self):
        return self.nome


class Envio(models.Model):
    item_id = models.CharField(max_length=30, unique=True)
    titulo = models.CharField(max_length=300)
    preco = models.DecimalField(max_digits=12, decimal_places=2)
    enviado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-enviado_em']
