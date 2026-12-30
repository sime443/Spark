import struct

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from . import work
from .models import Activity, Attachment, Brick, Finding, SolutionLike, SolutionLink
from .nectar import build_id


def mp4():
    def box(name, data):
        return struct.pack(">I4s", 8+len(data), name)+data
    handler = box(b"hdlr", bytes(8)+b"vide"+bytes(12))
    return (box(b"ftyp", b"isom"+bytes(4))+box(b"moov", box(b"trak", box(b"mdia", handler)))+
            box(b"mdat", bytes(16)))


class SolutionTests(TestCase):
    def setUp(self):
        self.a, self.b = [get_user_model().objects.create_user(n) for n in ("em", "kay")]
        root = Brick.objects.get(pk=build_id())
        self.first = Brick.objects.create(parent=root, title="Palette", criteria="Check contrast",
                                          state="done", assignee=self.a)
        self.accepted = Finding.objects.create(brick=self.first, author=self.a, reviewer=self.b,
                                                kind="delivery", decision="accepted", summary="Colour set")
        self.target = Brick.objects.create(parent=root, title="Map", state="working", assignee=self.b)
        self.path = f"/tasks/{self.target.pk}/act/"
        self.source = f"/tasks/{self.first.pk}/act/"
        self.link = dict(action="connect", result=self.accepted.pk, reason="Border colour")
        self.client.force_login(self.b)

    def test_connections_require_a_real_accepted_source(self):
        self.assertEqual(self.client.post(self.source,self.link).status_code,403)
        self.client.force_login(self.a)
        self.assertEqual(self.client.post(self.source,self.link).status_code,409)
        self.assertEqual(self.client.post(self.path,self.link).status_code,403)
        self.client.force_login(self.b)
        for status in ("pending","changes"):
            self.accepted.decision=status
            self.accepted.save()
            self.assertEqual(self.client.post(self.path,self.link).status_code,404)
            self.assertEqual(self.client.post(self.source,dict(self.link,action="like")).status_code,404)
        self.assertFalse(SolutionLink.objects.exists())

    def test_one_link_two_directions_and_removal_without_changing_review(self):
        self.assertEqual(self.client.post(self.path,self.link).status_code,200)
        self.assertEqual(self.client.post(self.path,self.link).status_code,409)
        data = self.client.get("/progress/data/").json()
        link, = data["connections"]
        self.assertEqual((link["task_id"],link["result_id"]), (self.target.pk,self.accepted.pk))
        self.assertEqual(Activity.objects.filter(transition__kind="connection").count(),2)
        self.assertEqual(self.client.post(self.path,dict(self.link,action="disconnect",link=link["id"])).status_code,200)
        self.assertFalse(SolutionLink.objects.exists())
        self.target.refresh_from_db()
        self.first.refresh_from_db()
        self.assertEqual((self.target.version,self.first.state),(1,"done"))

    def test_cross_project_and_visibility(self):
        self.target.project = "Garden"
        self.target.save()
        self.assertEqual(self.client.post(self.path,self.link).status_code,403)
        self.assertEqual(self.client.post(self.path,dict(self.link,permission="yes")).status_code,200)
        work.set_archived(self.b,self.target.pk,1,removed=True)
        self.assertFalse(self.client.get("/progress/data/").json()["connections"])

    def test_voting_is_reversible_and_does_not_count_as_work(self):
        action=dict(action="like", result=self.accepted.pk)
        previous=self.client.get("/updates/").json()["revision"]
        for _ in range(2):
            self.assertEqual(self.client.post(self.source,action).status_code,200)
        self.assertEqual(SolutionLike.objects.count(),1)
        self.client.force_login(self.a)
        key=str(self.accepted.pk)
        self.assertEqual(self.client.get("/updates/?votes=1").json()["hearts"][key],[1,False])
        self.assertEqual(self.client.post(self.source,action).json()["hearts"][key],[2,True])
        self.assertEqual(self.client.post(self.source,dict(action,action="unlike")).json()["hearts"][key],[1,False])
        self.assertEqual(self.client.get("/updates/").json()["revision"],previous)
        self.client.logout()
        self.assertEqual(self.client.post(self.source,action).status_code,302)

    def test_short_video_requires_membership_and_supports_seek(self):
        def post(data):
            return self.client.post(self.path,dict(action="attach",version=1,
                                    image=SimpleUploadedFile("clip.mp4",data,content_type="video/mp4")))
        for raw in [b"nope",mp4()[:-3],mp4().replace(b"vide",b"soun"),bytes(5*1024*1024+1)]:
            self.assertEqual(post(raw).status_code,400)
        self.assertEqual(post(mp4()).status_code,302)
        item=Attachment.objects.get()
        path=f"/tasks/{self.target.pk}/images/{item.pk}/"
        partial=self.client.get(path,HTTP_RANGE="bytes=3-12")
        self.assertEqual((partial.status_code,partial.content,partial["Content-Type"]),(206,mp4()[3:13],"video/mp4"))
        self.assertEqual(self.client.get(path,HTTP_RANGE="bytes=10000-").status_code,416)
        self.assertEqual(self.client.get(path,HTTP_RANGE="bytes=-5").content,mp4()[-5:])
        self.assertEqual(self.client.get(path.replace(self.path[:-4],self.source[:-4])).status_code,404)
        self.client.logout()
        self.assertEqual(self.client.get(path).status_code,302)
