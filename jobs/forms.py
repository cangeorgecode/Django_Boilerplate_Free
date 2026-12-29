from django import forms

from uploads.models import MediaAsset


class JobCreateForm(forms.Form):
    input_file = forms.ModelChoiceField(
        queryset=MediaAsset.objects.none(),
        required=False,
        label="Input file",
        empty_label="(no file)",
        widget=forms.Select(attrs={"class": "select select-bordered w-full"}),
    )

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if user is not None:
            self.fields["input_file"].queryset = user.media_assets.filter(
                status=MediaAsset.Status.VALIDATED
            ).order_by("-created_at")
