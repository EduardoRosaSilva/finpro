from django import forms
from django.contrib.auth.forms import UserCreationForm, AuthenticationForm
from django.contrib.auth.models import User
from django.db.models import Q


class RegistroUsuarioForm(UserCreationForm):
    email = forms.EmailField(
        label="E-mail",
        required=True,
        help_text="Obrigatório: enviaremos um link de confirmação para liberar o seu primeiro acesso."
    )

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "email")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['username'].label = "Nome de usuário"
        self.fields['username'].help_text = "Identificador único sem espaços (ex: eduardorosa)."
        self.fields['username'].widget.attrs.update({
            'autocomplete': 'username',
            'autocapitalize': 'none',
            'autocorrect': 'off',
            'spellcheck': 'false',
        })
        self.fields['email'].widget.attrs.update({
            'autocomplete': 'email',
            'autocapitalize': 'none',
            'autocorrect': 'off',
            'spellcheck': 'false',
        })
        self.fields['password1'].label = "Senha"
        self.fields['password1'].help_text = "Mínimo de 8 caracteres."
        self.fields['password1'].widget = forms.PasswordInput(
            render_value=False,
            attrs={'autocomplete': 'new-password'},
        )
        self.fields['password2'].label = "Confirmar senha"
        self.fields['password2'].help_text = "Repita a senha escolhida."
        self.fields['password2'].widget = forms.PasswordInput(
            render_value=False,
            attrs={'autocomplete': 'new-password'},
        )

    def clean_username(self):
        username = self.cleaned_data.get('username', '').strip().lower()
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("Este nome de usuário já está em uso.")
        return username

    def clean_email(self):
        email = (self.cleaned_data.get('email') or '').strip().lower()
        if not email:
            raise forms.ValidationError("Informe um endereço de e-mail válido.")
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("Este endereço de e-mail já está vinculado a outra conta.")
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = (self.cleaned_data.get('email') or '').strip().lower()
        if commit:
            user.save()
        return user


class LoginUsuarioForm(AuthenticationForm):
    error_messages = {
        "invalid_login": "E-mail, nome de usuário ou senha inválidos.",
        "inactive": "Esta conta está inativa. Entre em contato com o suporte.",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['username'].label = "E-mail ou nome de usuário"
        self.fields['username'].widget.attrs.update({
            'id': 'id_username',
            'autocomplete': 'username',
            'autocapitalize': 'none',
            'autocorrect': 'off',
            'spellcheck': 'false',
            'placeholder': 'voce@exemplo.com ou usuario',
            'required': True,
        })
        self.fields['password'].label = "Senha"
        self.fields['password'].widget = forms.PasswordInput(
            render_value=False,
            attrs={
                'id': 'id_password',
                'autocomplete': 'current-password',
                'placeholder': 'Digite sua senha',
                'required': True,
            },
        )

    def clean_username(self):
        identificador = self.cleaned_data.get('username', '').strip()
        if not identificador:
            return identificador
        user_obj = User.objects.filter(
            Q(username__iexact=identificador) | Q(email__iexact=identificador)
        ).first()
        return user_obj.username if user_obj else identificador.lower()


class VincularEmailForm(forms.Form):
    email = forms.EmailField(label="Seu melhor e-mail", max_length=254)

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

    def clean_email(self):
        email = self.cleaned_data.get('email', '').strip().lower()
        qs = User.objects.filter(email__iexact=email)
        if self.user:
            qs = qs.exclude(pk=self.user.pk)
        if qs.exists():
            raise forms.ValidationError("Este e-mail já está em uso por outra conta.")
        return email
