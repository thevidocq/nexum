/** The longest reply of a model whose limit is not set, as the backend works it out (`providers.automatic_reply_limit`):
 *  a quarter of the context window, never more than 64,000 tokens. */
export const automaticReplyLimit = (contextWindow: number) => Math.min(64_000, Math.floor(contextWindow / 4));

/** The highest value accepted: the rest of the window is for what the model reads. */
export const highestReplyLimit = (contextWindow: number) => Math.floor(contextWindow / 2);
