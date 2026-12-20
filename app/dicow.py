"""v2.83: DiCoW (BUT Speech@FIT, Brno; CC BY 4.0): a Whisper large-v3-turbo taught to write down one chosen person while others
talk, when told who speaks when. This reads the downloaded weights with PyTorch, which pyannote brought along: no other package,
and none of the program code in the download is run. Pieces of up to 30 s; greedy."""
from pathlib import Path

MODEL = "BUT-FIT/DiCoW_v3_2"
REVISION = "00a09c622bf58c34fdc76c3b5676f4da706f2a8e"
FILES = ["model.safetensors", "tokenizer.json", "config.json"]
SIZE = "3.8 GB"
RATE, LONGEST = 16000, 30.0
FRAMES = 1500          # 30 s, 50 a second
_START, _END = 50258, 50257
_ENGLISH, _TRANSCRIBE, _ZERO = 50259, 50360, 50365   # _ZERO: <|0.00|>, then one for every 0.02 s
_HEADS = 20


def folder():
    """The folder with the model when it is on this PC, or None. Never downloads."""
    try:
        from huggingface_hub import try_to_load_from_cache
        found = [try_to_load_from_cache(MODEL, f, revision=REVISION) for f in FILES]
    except Exception:
        return None
    return Path(found[0]).parent if all(isinstance(f, str) and Path(f).is_file() for f in found) else None


def who_speaks(turns, who, start, length, frames=FRAMES):
    """The four rows DiCoW wants, 50 values a second: nobody, only `who`, only others, `who` and others. turns: [(start, end,
    speaker)] in seconds of the recording; the piece begins at `start`."""
    import numpy as np
    me, others = np.zeros(frames, bool), np.zeros(frames, bool)
    for a, b, speaker in turns:
        x, y = round((max(a, start) - start) * 50), round((min(b, start + length) - start) * 50)
        if y > x:
            (me if speaker == who else others)[max(0, x):min(frames, y)] = True
    return np.stack([~me & ~others, me & ~others, ~me & others, me & others]).astype("float32")


class Dicow:
    def __init__(self, where, device="cuda"):
        import torch
        from safetensors.torch import load_file
        from tokenizers import Tokenizer
        self.torch = torch
        self.device = "cuda" if device == "cuda" and torch.cuda.is_available() else "cpu"
        kind = torch.float16 if self.device == "cuda" else torch.float32
        w = load_file(str(Path(where) / "model.safetensors"))
        # the parts for training (CTC) are left out: a seventh of the memory
        self.w = {k.removeprefix("model."): v.to(self.device, kind) for k, v in w.items()
                  if not any(x in k for x in ("lm_head", "subsample", "additional_self", "proj_out"))}
        self.kind = kind
        self.tokens = Tokenizer.from_file(str(Path(where) / "tokenizer.json"))
        self.layers = 1 + max(int(k.split(".")[2]) for k in self.w if k.startswith("encoder.layers."))
        self.deep = 1 + max(int(k.split(".")[2]) for k in self.w if k.startswith("decoder.layers."))
        from faster_whisper.feature_extractor import FeatureExtractor
        self.ear = FeatureExtractor(feature_size=128)
        from .dicow_rules import silent_tokens
        self.silent = torch.tensor(silent_tokens(self.tokens), device=self.device)

    def _line(self, name, x):
        return self.torch.nn.functional.linear(x, self.w[name + ".weight"], self.w.get(name + ".bias"))

    def _norm(self, name, x):
        return self.torch.nn.functional.layer_norm(x, (x.shape[-1],), self.w[name + ".weight"], self.w[name + ".bias"])

    def _heads(self, x):
        return x.view(x.shape[0], -1, _HEADS, x.shape[-1] // _HEADS).transpose(1, 2)

    def _attend(self, name, x, keys=None, values=None, causal=False):
        q = self._heads(self._line(name + ".q_proj", x))
        if keys is None:
            keys, values = self._heads(self._line(name + ".k_proj", x)), self._heads(self._line(name + ".v_proj", x))
        out = self.torch.nn.functional.scaled_dot_product_attention(q, keys, values, is_causal=causal)
        return self._line(name + ".out_proj", out.transpose(1, 2).flatten(2))

    def _told(self, name, x, rows):
        """The heart of DiCoW: every moment is coloured by who speaks in it."""
        out = 0
        for i, part in enumerate(("silence", "target", "non_target", "overlap")):
            out = out + (x * self.w[f"{name}.{part}_linear.weight"] + self.w[f"{name}.{part}_linear.bias"]) * rows[:, i, :, None]
        return out

    def _encode(self, mel, rows):
        f, e = self.torch.nn.functional, "encoder."
        x = f.gelu(f.conv1d(mel, self.w[e + "conv1.weight"], self.w[e + "conv1.bias"], padding=1))
        x = f.gelu(f.conv1d(x, self.w[e + "conv2.weight"], self.w[e + "conv2.bias"], stride=2, padding=1)).transpose(1, 2)
        x = self._told(e + "initial_fddt", x, rows) + self.w[e + "embed_positions.weight"]
        for i in range(self.layers):
            n = f"{e}layers.{i}"
            if f"{e}fddts.{i}.target_linear.weight" in self.w:
                x = self._told(f"{e}fddts.{i}", x, rows)
            x = x + self._attend(n + ".self_attn", self._norm(n + ".self_attn_layer_norm", x))
            x = x + self._line(n + ".fc2", f.gelu(self._line(n + ".fc1", self._norm(n + ".final_layer_norm", x))))
        return self._norm(e + "layer_norm", x)

    @staticmethod
    def _times(score, said, step):
        """Whisper's rules for the moments between the words: one first, then in pairs, never back in time."""
        no = -float("inf")
        if step == 0:
            score[:, :_ZERO] = no; return
        for i, row in enumerate(said.tolist()):
            times = [t for t in row if t >= _ZERO]
            last, before = row[-1] >= _ZERO, len(row) < 2 or row[-2] >= _ZERO
            if last and before:
                score[i, _ZERO:] = no          # words must follow
            elif last:
                score[i, :_END] = no           # the next line's start, or the end
            if times:
                score[i, _ZERO:times[-1] + (0 if last and not before else 1)] = no
            p = score[i].log_softmax(-1)
            if p[_ZERO:].logsumexp(-1) > p[:_ZERO].max():
                score[i, :_ZERO] = no

    def _lines(self, row, sure):
        out, begin, words, ps = [], 0.0, [], []
        for t, p in zip(row + [None], sure[:len(row)] + [0.0]):
            if t is not None and t < _ZERO:
                words.append(t); ps.append(p); continue
            if words:
                text = self.tokens.decode(words).strip()
                if text:
                    out.append((begin, LONGEST if t is None else (t - _ZERO) * 0.02, text, sum(ps) / len(ps)))
                words, ps = [], []
            if t is not None:
                begin = (t - _ZERO) * 0.02
        return out

    def write(self, pieces, most=220):
        """pieces: [(samples of up to 30 s, who_speaks rows)] -> a list for each piece: [(start, end, text, mean log chance of
        its words)], seconds from the start of the piece."""
        import numpy as np
        torch, f = self.torch, self.torch.nn.functional
        with torch.inference_mode():
            mel = np.stack([self.ear(np.pad(s[:RATE * 30], (0, max(0, RATE * 30 - len(s)))), padding=0)[:, :3000] for s, _r in pieces])
            heard = self._encode(torch.from_numpy(mel).to(self.device, self.kind), torch.from_numpy(np.stack([r for _s, r in pieces])).to(self.device, self.kind))
            cross = [(self._heads(self._line(f"decoder.layers.{i}.encoder_attn.k_proj", heard)),
                      self._heads(self._line(f"decoder.layers.{i}.encoder_attn.v_proj", heard))) for i in range(self.deep)]
            n = len(pieces)
            words = torch.tensor([[_START, _ENGLISH, _TRANSCRIBE]] * n, device=self.device)
            first, new, past = words.shape[1], words, [None] * self.deep
            done, chances = torch.zeros(n, dtype=torch.bool, device=self.device), []
            for step in range(most):
                at = words.shape[1] - new.shape[1]
                x = self.w["decoder.embed_tokens.weight"][new] + self.w["decoder.embed_positions.weight"][at:at + new.shape[1]]
                for i in range(self.deep):
                    d = f"decoder.layers.{i}"
                    y = self._norm(d + ".self_attn_layer_norm", x)
                    k, v = self._heads(self._line(d + ".self_attn.k_proj", y)), self._heads(self._line(d + ".self_attn.v_proj", y))
                    if past[i] is not None:
                        k, v = torch.cat([past[i][0], k], 2), torch.cat([past[i][1], v], 2)
                    past[i] = (k, v)
                    x = x + self._attend(d + ".self_attn", y, k, v, causal=step == 0)
                    x = x + self._attend(d + ".encoder_attn", self._norm(d + ".encoder_attn_layer_norm", x), *cross[i])
                    x = x + self._line(d + ".fc2", f.gelu(self._line(d + ".fc1", self._norm(d + ".final_layer_norm", x))))
                score = f.linear(self._norm("decoder.layer_norm", x[:, -1]), self.w["decoder.embed_tokens.weight"]).float()
                score[:, self.silent] = -float("inf")
                self._times(score, words[:, first:], step)
                logp = score.log_softmax(-1)
                best, pick = logp.max(-1)
                pick = torch.where(done, _END, pick)
                chances.append(best)
                new = pick[:, None]; words = torch.cat([words, new], 1)
                done |= pick == _END
                if bool(done.all()):
                    break
            rows, sure = words[:, first:].tolist(), torch.stack(chances, 1).tolist()
        return [self._lines(row[:row.index(_END)] if _END in row else row, p) for row, p in zip(rows, sure)]
