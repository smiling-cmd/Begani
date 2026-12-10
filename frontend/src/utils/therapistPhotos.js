import therapistPhoto01 from '../../../backend/media/therapist_profiles/therapist-01.png';
import therapistPhoto02 from '../../../backend/media/therapist_profiles/therapist-02.png';
import therapistPhoto03 from '../../../backend/media/therapist_profiles/therapist-03.png';
import therapistPhoto04 from '../../../backend/media/therapist_profiles/therapist-04.png';
import therapistPhoto05 from '../../../backend/media/therapist_profiles/therapist-05.png';
import therapistPhoto06 from '../../../backend/media/therapist_profiles/therapist-06.png';
import therapistPhoto07 from '../../../backend/media/therapist_profiles/therapist-07.png';
import therapistPhoto08 from '../../../backend/media/therapist_profiles/therapist-08.png';
import therapistPhoto09 from '../../../backend/media/therapist_profiles/therapist-09.png';
import therapistPhoto10 from '../../../backend/media/therapist_profiles/therapist-10.png';
import therapistPhoto11 from '../../../backend/media/therapist_profiles/therapist-11.png';
import therapistPhoto12 from '../../../backend/media/therapist_profiles/therapist-12.png';
import therapistPhoto13 from '../../../backend/media/therapist_profiles/therapist-13.png';

const bundledPhotos = {
  'therapist-01.png': therapistPhoto01,
  'therapist-02.png': therapistPhoto02,
  'therapist-03.png': therapistPhoto03,
  'therapist-04.png': therapistPhoto04,
  'therapist-05.png': therapistPhoto05,
  'therapist-06.png': therapistPhoto06,
  'therapist-07.png': therapistPhoto07,
  'therapist-08.png': therapistPhoto08,
  'therapist-09.png': therapistPhoto09,
  'therapist-10.png': therapistPhoto10,
  'therapist-11.png': therapistPhoto11,
  'therapist-12.png': therapistPhoto12,
  'therapist-13.png': therapistPhoto13,
};

export function resolveTherapistPhoto(profileImage) {
  if (!profileImage) return '';

  const path = String(profileImage).split(/[?#]/, 1)[0];
  const filename = path.slice(path.lastIndexOf('/') + 1);
  return bundledPhotos[filename] || profileImage;
}
