<script lang="ts">
  /* Final deployed model configuration. */
</script>

<article class="about">
  <h1>About Cavendish</h1>
  <p class="lead">
    Cavendish estimates a banana's ripeness stage (Unripe, Ripe, Overripe or
    Spoilage) and how many days of shelf life it has left, from camera views or
    photos.
  </p>

  <section>
    <h2>How it works</h2>
    <ol>
      <li>The camera picture or uploaded photo goes to a detector that finds the banana.</li>
      <li>The banana is cut out and placed on a grey background, the same way the training images were prepared.</li>
      <li>One network reads the ripeness stage; a separate network estimates the remaining days.</li>
      <li>Measure repeats this for every view collected over five seconds and averages them.</li>
    </ol>
    <p>
      Confidence is how sure the model is about the banana in front of it. It is
      not the model's accuracy.
    </p>
  </section>

  <section>
    <h2>Model</h2>
    <p>
      This system runs <strong>EfficientNet-B0</strong>, trained from scratch for
      both ripeness classification and shelf-life estimation. Selected from the
      seven-model comparative evaluation, it achieved the lowest shelf-life error
      (2.39 days MAE), the strongest recall on Overripe bananas (61.9%), and the
      fewest multi-stage errors (0.61%).
    </p>
  </section>

  <section>
    <h2>Study</h2>
    <p class="title">
      Cavendish Quality and Shelf-Life Predictive Analytics: A Comparative
      Design and Evaluation of Deep Learning Models
    </p>
    <p class="who">James Kirby Orias · Benedict Leyros XVI</p>
    <p class="who">BSIT, Caraga State University · 2026</p>
  </section>
</article>

<style>
  .about {
    max-width: 720px;
    background: var(--surface); border: 1px solid var(--line); border-radius: var(--r-md);
    padding: var(--s-6);
  }
  h1 { font-size: 22px; }
  .lead { margin-top: var(--s-3); font-size: 16px; color: var(--ink-2); }
  section { margin-top: var(--s-6); padding-top: var(--s-5); border-top: 1px solid var(--line); }
  h2 { font-size: 15px; margin-bottom: var(--s-3); }
  p + p, ol + p { margin-top: var(--s-3); }
  ol { margin: 0; padding-left: 1.4em; display: grid; gap: var(--s-1); }
  .title { font-weight: 500; }
  .who { color: var(--muted); font-size: 14px; margin-top: var(--s-1) !important; }
  @media (max-width: 620px) {
    .about { padding: var(--s-4); }
  }
</style>
