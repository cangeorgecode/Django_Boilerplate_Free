from django import forms

from uploads.models import UploadedFile


class JobCreateForm(forms.Form):
    input_file = forms.ModelChoiceField(
        queryset=UploadedFile.objects.none(),
        required=False,
        label="Input file",
        empty_label="(no file)",
        widget=forms.Select(attrs={"class": "select select-bordered w-full"}),
    )

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if user is not None:
            self.fields["input_file"].queryset = user.uploaded_files.filter(
                status=UploadedFile.Status.READY
            ).order_by("-created_at")
