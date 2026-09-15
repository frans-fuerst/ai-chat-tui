P = {
    "messages": [
        {"role": "user", "content": "Hello"},
        {
            "role": "assistant",
            "content": "Hi there! 😊 How can I help you today? Whether you have a question, need advice, or just want to chat—I'm here for you!",
        },
        {"role": "user", "content": "Hello again"},
    ],
    "stream": True,
    "reasoning_format": "auto",
    "temperature": 0.8,
    "max_tokens": -1,
    "dynatemp_range": 0,
    "dynatemp_exponent": 1,
    "top_k": 40,
    "top_p": 0.95,
    "min_p": 0.05,
    "xtc_probability": 0,
    "xtc_threshold": 0.1,
    "typ_p": 1,
    "repeat_last_n": 64,
    "repeat_penalty": 1.1,
    "presence_penalty": 0,
    "frequency_penalty": 0,
    "dry_multiplier": 0,
    "dry_base": 1.75,
    "dry_allowed_length": 2,
    "dry_penalty_last_n": -1,
    "samplers": [
        "penalties",
        "dry",
        "top_n_sigma",
        "top_k",
        "typ_p",
        "top_p",
        "min_p",
        "xtc",
        "temperature",
    ],
    "timings_per_token": True,
}

        #self.conversation.update(
        #    f"{answer}"
        #    f"\n\n---\n"
        #    f"\n```yaml\n{yaml.dump(data)}\n```\n\n"
        #    f"{data.get('usage', {}).get('total_tokens', 0)} / {dur:.2f}s "
        #    f"=> {data.get('usage', {}).get('total_tokens', 0) / dur:.2f}T/s"
        #)
