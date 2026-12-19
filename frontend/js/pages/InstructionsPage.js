/**
 * InstructionsPage — renders the Work Center PDF Slide Viewer.
 */
import { defaultStateStore } from '../core/StateStore.js';
import { AppHeaderNav } from '../gui/AppHeaderNav.js';
import { PdfSlideViewer } from '../gui/PdfSlideViewer.js';

export class InstructionsPage {
  async init() {
    await new AppHeaderNav().init();
    const params = new URLSearchParams(window.location.search);
    const puId = defaultStateStore.getActivePuId();
    const stageKey = params.get('stage') || '';
    const mountEl = document.getElementById('instructions-viewer-root') || document.querySelector('main');
    if (mountEl) {
      await new PdfSlideViewer(mountEl, { puId, stageKey }).load();
    }
  }
}

document.addEventListener('DOMContentLoaded', () => new InstructionsPage().init());
